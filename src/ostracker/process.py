# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""Updating one entry: what's wanted (plan), then fetching it (run).

    plan(eid, entry, settings, root)      -> Plan: the releases and files wanted, per release line
    run(plan, settings, root, ...)        -> [Outcome]: downloads, checks, archives, saves the manifest

The steps for each release line:
 1. The fetcher lists the release; only files of followed editions and CPU types are wanted.
 2. A rolling build newer than the one on disk waits until the entry's download frequency says
    it's due (monthly by default).
 3. Each wanted file needs a published checksum: from the release feed, or from the checksum file
    the project publishes next to it, whose signature is checked first (checks.py).
 4. Files are downloaded (resuming, checked against that checksum); a project that signs each
    image (Arch) has the image's own signature checked too.
 5. The checksum files, signatures and new images take their place in the line's folder; the
    previous version's files move to _archive/<version>/; the line's keep count is applied.
 6. A line that has reached end of life has its files moved to its archive.
Everything that changes the folders runs inside the collection lock.
"""
import dataclasses
import shutil
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

SMALL_LIMIT = 4 * 1024 * 1024        # checksum files and signatures are never bigger than this
NEWEST = "newest"                    # in a system's "lines": follow its newest ready release (pick_newest)


@dataclass
class Plan:
    eid: str
    entry: dict
    folder: object                                # the entry's folder (Path)
    manifest: dict
    releases: list = field(default_factory=list)  # [(Release, [Asset wanted])]
    waiting: list = field(default_factory=list)   # [(Release, "due on YYYY-MM-DD")]: rolling, not due yet
    ended: list = field(default_factory=list)     # release lines on disk that reached end of life
    errors: list = field(default_factory=list)    # [(channel, message)]
    newest: str = ""                              # the stable release Newest follows ("" = none, or Newest is off)
    newest_waiting: list = field(default_factory=list)  # [(line, ["edition (cpu)"])]: releases Newest passed over


@dataclass
class Outcome:
    eid: str
    line: str
    version: str
    downloaded: list = field(default_factory=list)   # [(name, bytes)]
    failed: list = field(default_factory=list)       # [(name, message)]
    archived: list = field(default_factory=list)     # [name]
    note: str = ""


# A file whose only check is one of these, with no signature: said so (OSMC publishes MD5 only).
# The SHA-256 worked out at download is still recorded, so verify checks it properly later.
UNVERIFIED = "NOT VERIFIED: the project publishes no checksum (its SHA-256 is recorded now, for verify)"
WEAK = {"md5": "MD5 only: the project publishes no stronger check", "sha1": "SHA-1 only: the project publishes no stronger check"}


def rp_of(release, asset):
    """A file's path in the entry's folder: <line>/<name>."""
    return f"{release.line}/{asset.name}"


def plan(eid, entry, settings, root, today=None):
    """What following `eid` means now. Network errors become Plan.errors, per channel."""
    today = today or date.today()
    folder = _folders.entry_folder(root, settings, eid, entry)
    manifest = _manifest.load_manifest(folder)
    p = Plan(eid, entry, folder, manifest)
    follow = settings["follow"].get(eid) or {}
    cpus = [c for c in settings.get("cpu") or ["x86-64"] if c in _lists.CPU_TYPES]
    editions = set(follow.get("editions") or [_lists.main_edition(entry)])
    # A board image (Raspberry Pi, Vero...) is chosen by the device it's for, not by CPU type: a
    # followed board edition is downloaded whatever CPU types are chosen, "other" (32-bit ARM) too
    boards = {ed["id"] for ed in entry["editions"] if ed["id"] in editions and ed["kind"] == "board"}
    fetch_cpus = cpus + [c for c in entry.get("cpu", {}) if c not in cpus] if boards else cpus
    lines = follow.get("lines")
    newest_on = lines is not None and NEWEST in lines
    ticked = set(lines or []) - {NEWEST}
    if lines is None:
        line_ok = _eol.line_filter(entry, today.isoformat())
    elif newest_on:                     # every supported release, to find the newest ready one
        supported = _eol.line_filter(entry, today.isoformat())
        line_ok = lambda line, v: line in ticked or line in _lists.CHANNELS or supported(line, v)  # noqa: E731
    else:
        line_ok = lambda line, v: line in ticked or line in _lists.CHANNELS  # noqa: E731
    seen_lines = set()
    for channel in follow.get("channels") or [_lists.first_channel(entry)]:
        spec = entry["channels"].get(channel)
        if spec is None:
            p.errors.append((channel, f"{entry['name']} has no {channel} channel"))
            continue
        try:
            releases = _sources.FETCHERS[spec["source"]](eid, entry, channel, spec, _sources.Want(fetch_cpus, line_ok, editions))
        except Exception as e:
            p.errors.append((channel, f"{type(e).__name__}: {e}" if not isinstance(e, RuntimeError) else str(e)))
            continue
        for r in releases:
            _sources.cpu_in_name(entry, r)
            seen_lines.add(r.line)
            wanted = [a for a in r.assets if a.edition in editions and (a.cpu in cpus or a.edition in boards)]
            state = _manifest.channel_state(manifest, r.line)
            if channel == "rolling" and state.get("version") and state["version"] != r.version and state.get("downloaded"):
                due = datetime.fromisoformat(state["downloaded"]).date() + timedelta(days=_settings.frequency_days(settings, eid))
                if today < due:
                    p.waiting.append((r, due.isoformat()))
                    continue
            p.releases.append((r, wanted))
    if newest_on:
        if not any(channel == "stable" for channel, _ in p.errors):
            p.newest, p.newest_waiting = pick_newest(p, editions, cpus, boards)
        keep = ticked | ({p.newest} if p.newest else set())
        p.releases = [(r, w) for r, w in p.releases if r.line in _lists.CHANNELS or r.line in keep]
        p.waiting = [(r, due) for r, due in p.waiting if r.line in _lists.CHANNELS or r.line in keep]
    if not p.errors:                    # only when the sources answered: a line no longer listed
        for line in manifest:           # and past its end of life is retired
            if line[:1].isdigit() and line not in seen_lines and _eol.supported(entry, line, "", today.isoformat()) is False:
                p.ended.append(line)
    return p


def offered(release):
    """{edition: {cpu, ...}}: what a release has files for."""
    out = {}
    for a in release.assets:
        out.setdefault(a.edition, set()).add(a.cpu)
    return out


def missing_for(have, editions, cpus, boards, reference):
    """What a release lacks for Newest, as ["edition (cpu)"]; [] = ready. `have` and `reference`
    are offered() maps: `reference` is the release Newest follows now (None: nothing on disk yet).
    Each followed edition is needed on every followed CPU type the reference had it for; an
    edition the reference didn't have (or no reference) needs one followed CPU type; a board
    edition needs a file for any CPU type."""
    out = []
    for ed in sorted(editions):
        got = have.get(ed, set())
        if ed in boards:
            if not got:
                out.append(ed)
            continue
        had = (reference or {}).get(ed, set())
        need = [c for c in cpus if c in had]
        if need:
            out += [f"{ed} ({c})" for c in need if c not in got]
        elif not got & set(cpus):
            out += [f"{ed} ({c})" for c in cpus]
    return out


def current_newest(manifest, lines):
    """The newest of these release lines with current files on disk (its manifest record), or ""."""
    on_disk = [line for line in lines if _manifest.channel_state(manifest, line)["files"]]
    return max(on_disk, key=_sources.version_key, default="")


def pick_newest(p, editions, cpus, boards):
    """Newest's release: the newest stable release missing nothing (missing_for, measured against
    the release Newest follows now), and the newer ones passed over: (line or "", [(line, missing)]).
    It never goes back past the release on disk: if that one lacks something now (an edition
    added that only an older release has) Newest stays on it, and if it isn't listed at all (a
    mirror being synced) Newest picks nothing this time."""
    stable = sorted((r for r, _ in p.releases if r.channel == "stable" and r.line[:1].isdigit()),
                    key=lambda r: _sources.version_key(r.line), reverse=True)
    have = {r.line: offered(r) for r in stable}
    on_disk = current_newest(p.manifest, [ln for ln in p.manifest if ln[:1].isdigit()
                                          and p.manifest[ln].get("channel", "stable") == "stable"])
    reference = have.get(on_disk)
    if on_disk:
        stable = [r for r in stable if _sources.version_key(r.line) >= _sources.version_key(on_disk)]
    waiting = []
    for r in stable:
        missing = missing_for(have[r.line], editions, cpus, boards, reference)
        if not missing:
            return r.line, waiting
        waiting.append((r.line, missing))
    return (on_disk if on_disk in have else ""), waiting


def todo(p, release, wanted):
    """The wanted files that aren't on disk yet (or are, but from a different upload)."""
    state = _manifest.channel_state(p.manifest, release.line)
    out = []
    for a in wanted:
        rec = state["files"].get(rp_of(release, a))
        if not (p.folder / rp_of(release, a)).is_file() or rec is None or (a.sig and rec.get("sig") != a.sig):
            out.append(a)
    return out


def _in_a_folder(asset, sums):
    """A checksum file may name each image with its folder (memtest86+: v9.10/mt86plus_9.10_x86_64.iso.zip):
    the one entry whose path ends with the image's name."""
    found = [h for name, h in sums.items() if name.endswith("/" + (asset.published or asset.name))]
    return found[0] if len(found) == 1 else ""


def _per_file_hash(asset, sums):
    """A checksum file made for one image (its name starts with the image's: x.iso.sha256) may
    hold a bare hash, or name the file differently (an alias): its only hash is the image's."""
    if not asset.checksums.rsplit("/", 1)[-1].startswith(asset.published or asset.name) or len(set(sums.values())) != 1:
        return ""
    return next(iter(sums.values()))


def fetch_small(url):
    """A checksum file or signature, as bytes."""
    with _net.http_open(url) as r:
        data = r.read(SMALL_LIMIT + 1)
    if len(data) > SMALL_LIMIT:
        raise RuntimeError(f"{url} is far too big for a checksum file or signature")
    return data


def sidecar_names(release):
    """{url: file name} for the checksum files and signatures saved beside a release's images.
    Two folders' files with the same name (Debian's iso-cd/SHA256SUMS and iso-hybrid/SHA256SUMS)
    are told apart by their folder: iso-cd_SHA256SUMS."""
    urls = {}
    for a in release.assets:
        for url in (a.checksums, sums_signature(a) if a.signs == "checksums" else ""):
            if url:
                urls[url] = a.folder
    base = {u: u.rsplit("/", 1)[-1] for u in urls}
    counts = {}
    for name in base.values():
        counts[name] = counts.get(name, 0) + 1
    return {u: (f"{urls[u]}_{n}" if counts[n] > 1 and urls[u] else n) for u, n in base.items()}


INLINE = "inline"           # sig_url for a clearsigned checksum file


def sums_signature(asset):
    """What _checked_sums checks the asset's checksum file with: its signature's URL, INLINE, or ""."""
    if asset.signs == "inline":
        return INLINE
    return asset.signature if asset.signs == "checksums" else ""


def _checked_sums(p, url, sig_url, cache, tmp):
    """(parsed checksums, signature status) for a checksum file; fetched and checked once per run."""
    if url not in cache:
        data = fetch_small(url)
        path = tmp / f"sums{len(cache)}"
        path.write_bytes(data)
        status = "none"
        if sig_url == INLINE:
            status = _checks.verify_signature(path, None, p.entry)      # raises BadSignature
        elif sig_url:
            sig = tmp / f"sig{len(cache)}"
            sig.write_bytes(fetch_small(sig_url))
            status = _checks.verify_signature(path, sig, p.entry)       # raises BadSignature
        text = data.decode("utf-8", "replace")
        if sig_url == INLINE:           # only what the signature covers: not lines added around it
            text = _checks.signed_text(text)
        cache[url] = (_checks.parse_checksums(text), status, path,
                      tmp / f"sig{len(cache)}" if sig_url and sig_url != INLINE else None)
    return cache[url]


def _download_from(p, a, base, line_dir, progress, settings=None):
    """download_part from the chosen server (`base`: a mirror's url, "" = official).

    If that fails (not there yet, a copy that doesn't match the official checksum, a dropped
    server), or stays below the minimum speed (settings "mirror_min_speed") for a while, this
    one file carries on from the fastest other server the mode allows (mirrors.failover_bases:
    the official server only when it's the fastest), resuming where it stopped. After
    SLOW_SWITCHES servers too slow for the minimum, it finishes from the fastest one seen: a
    speed setting never stops a download. The choice itself stays; each switch is logged."""
    settings = settings or {}
    if not _mirrors.entry_mirrors(p.entry) or not a.url.startswith(p.entry["mirrors"]["official"]):
        return _timed(a, line_dir, progress)                    # only the official server has it
    limit = _mirrors.min_speed(settings)
    tried, slow = [], {}                                        # bases tried; base -> its speed

    def name(b):
        return _mirrors.base_name(p.entry, b) if b else f"{_mirrors.official_host(p.entry)} (official)"
    current, last = base, None
    progress = _Watched(progress)
    for _ in range(_mirrors.FAILOVER_CANDIDATES + _mirrors.SLOW_SWITCHES + 2):
        settle = len(slow) > _mirrors.SLOW_SWITCHES or (current in slow)
        url = _mirrors.mirror_url(p.entry, current, a.url) if current else a.url
        try:
            return _timed(dataclasses.replace(a, url=url) if url != a.url else a, line_dir, progress,
                          min_speed=None if settle else limit, any_server=True)
        except _download.SlowDownload as e:
            slow[current] = e.speed
            why = f"{_files.human(e.speed)}/s, below the minimum of {_files.human(limit)}/s"
        except Exception as e:
            if progress.raised is e:             # the caller stopping it (the web app's Pause,
                raise                            # Cancel, Remove): not the server's fault
            last = e
            why = str(e)
        tried.append(current)
        _logs.LOG.warning(f"{p.eid}: {a.name} from {name(current)}: {why}")
        choices = [] if len(slow) > _mirrors.SLOW_SWITCHES else \
            _mirrors.failover_bases(p.eid, p.entry, settings, a.url, tried)
        if choices:
            nxt = choices[0]
        elif slow:                         # nothing faster left: finish from the fastest seen
            nxt = max(slow, key=slow.get)
        else:
            raise last
        print(f"  {a.name}: {name(current)}: {why}: switching to {name(nxt)} for this download", flush=True)
        _logs.LOG.warning(f"{p.eid}: {a.name}: switched to {name(nxt)} for this download")
        current = nxt
    raise last or RuntimeError("no server could deliver it")


class _Watched:
    """The progress object, noting what its own methods raise: that's the caller stopping the
    download (the web app's Pause, Cancel, Remove), which no other server would get past."""
    def __init__(self, progress):
        self._progress, self.raised = progress, None

    def __getattr__(self, attr):
        value = getattr(self._progress, attr)
        if not callable(value):
            return value

        def call(*args, **kw):
            try:
                return value(*args, **kw)
            except BaseException as e:
                self.raised = e
                raise
        return call


def _timed(a, line_dir, progress, **kw):
    """download_part, noting how fast it went (for the Settings page's "your downloads")."""
    start, before = time.monotonic(), _part_size(a, line_dir)
    result = _download.download_part(a, line_dir, progress, **kw)
    got = result[0].stat().st_size - before
    spent = time.monotonic() - start
    if got > 20_000_000 and spent > 0:
        _mirrors.record_download_speed(got / spent)
    return result


def _part_size(a, line_dir):
    try:
        return _download._part_paths(line_dir, a)[0].stat().st_size
    except OSError:
        return 0


def run(p, settings, root, progress_cls=None, dry_run=False, today=None):
    """Fetch what the plan wants. Returns [Outcome], one per release line touched."""
    progress_cls = progress_cls or _download.Progress
    today = today or date.today()
    outcomes = []
    with _lock.COLLECTION_LOCK.hold(root):
        for release, wanted in p.releases:
            outcomes.append(_run_release(p, settings, release, wanted, progress_cls, dry_run, today))
        for line in p.ended:
            outcomes.append(_retire_line(p, settings, line, dry_run))
        if not dry_run and (any(o.downloaded or o.archived for o in outcomes) or p.releases):
            for release, _ in p.releases:
                st = _manifest.channel_state(p.manifest, release.line)
                st["checked"] = today.isoformat()
                p.manifest[release.line] = st
            _manifest.save_manifest(p.folder, p.manifest)
    return outcomes


def _run_release(p, settings, release, wanted, progress_cls, dry_run, today):
    out = Outcome(p.eid, release.line, release.version)
    state = _manifest.channel_state(p.manifest, release.line)
    need = todo(p, release, wanted)
    if not need:
        out.note = "up to date"
        if not dry_run:
            _apply_keep(p, settings, release.line, out)
        return out
    if dry_run:
        out.note = "would download: " + ", ".join(a.name for a in need)
        return out
    line_dir = p.folder / release.line
    line_dir.mkdir(parents=True, exist_ok=True)
    tmp = line_dir / ".ostracker-tmp"
    tmp.mkdir(exist_ok=True)
    try:
        # Checksums first: a file without a published checksum isn't downloaded at all.
        cache, ready = {}, []
        for a in need:
            try:
                if a.checksums:
                    sums, _status, _path, _sig = _checked_sums(p, a.checksums, sums_signature(a), cache, tmp)
                    a.digest = a.digest or sums.get(a.published or a.name, "") or _in_a_folder(a, sums) or _per_file_hash(a, sums)
                if not a.digest and "unverified" not in p.entry:
                    raise RuntimeError("no published checksum for it")
                ready.append(a)
            except Exception as e:
                out.failed.append((a.name, str(e)))
        problem = _files.check_disk_space(line_dir, [(a, None) for a in ready])
        if problem:
            out.failed += [(a.name, problem) for a in ready]
            return out
        delivered = {}                       # (edition, cpu) -> the file delivered for it
        base = ""
        if ready:
            try:
                base = _mirrors.choose_mirror(p.eid, p.entry, settings, [a.url for a in ready])
            except Exception as e:                  # e.g. the mirror cache can't be written
                _logs.LOG.warning(f"{p.eid}: choosing a mirror failed ({e}): using the official server")
                print(f"  {p.entry['name']}: choosing a mirror failed ({e}): using the official server", flush=True)
        if base:
            print(f"  {p.entry['name']}: downloading from {_mirrors.base_name(p.entry, base)}", flush=True)
        with progress_cls([a.size or 0 for a in ready]) as progress:
            for a in ready:
                try:
                    part, sha = _download_from(p, a, base, line_dir, progress, settings)
                    status = "none"
                    if a.checksums:
                        status = cache[a.checksums][1]
                    if a.signs == "file" and a.signature:
                        sig_name = a.signature.rsplit("/", 1)[-1]          # as published: .sig, .asc, .gpg
                        if a.published and sig_name.startswith(a.published):   # follows the saved name
                            sig_name = a.name + sig_name[len(a.published):]
                        sig = tmp / sig_name
                        sig.write_bytes(fetch_small(a.signature))
                        try:
                            status = _checks.verify_signature(part, sig, p.entry)
                        except _checks.BadSignature:
                            part.unlink(missing_ok=True)
                            raise
                        before = state.get("sidecars", {}).get(sig_name)
                        if before and before != (a.version or release.version):
                            # the same name for a new build's signature: the old one goes with
                            # its image to the archive, not overwritten
                            if _files.archive_file(line_dir / sig_name, before):
                                out.archived.append(f"{release.line}/{sig_name}")
                        shutil.copyfile(sig, line_dir / sig_name)
                        state.setdefault("sidecars", {})[sig_name] = a.version or release.version
                    dest = line_dir / a.name
                    old = state["files"].get(rp_of(release, a))
                    new_version = a.version or release.version
                    if dest.is_file() and old and old.get("version") and old["version"] != new_version:
                        # The same name for a new build (Debian's weekly debian-testing-amd64-netinst.iso):
                        # the old one goes to the archive under its own version first
                        if _files.archive_file(dest, old["version"], old.get("sha256")):
                            out.archived.append(rp_of(release, a))
                    part.replace(dest)
                    state["files"][rp_of(release, a)] = {
                        "key": release.key, "version": a.version or release.version, "sig": a.sig, "sha256": sha,
                        "edition": a.edition, "cpu": a.cpu, "signature": status if a.digest else "not verified"}
                    if not a.digest and UNVERIFIED not in out.note:
                        out.note = "; ".join(filter(None, [out.note, UNVERIFIED]))
                    weak = a.digest.split(":", 1)[0]
                    if weak in WEAK and status in ("none", "") and WEAK[weak] not in out.note:
                        out.note = "; ".join(filter(None, [out.note, WEAK[weak]]))
                    delivered[(a.edition, a.cpu)] = rp_of(release, a)
                    out.downloaded.append((a.name, dest.stat().st_size))
                    _logs.LOG.info(f"downloaded {dest} (signature: {status})")
                except Exception as e:
                    out.failed.append((a.name, str(e)))
                    _logs.LOG.error(f"{p.eid}: {a.name}: {e}")
        # Older files of what was just delivered (an older version, or an older build of the same
        # version: Rocky's rebuilt boot image) move to the archive, under their own version
        for rp, rec in list(state["files"].items()):
            if delivered.get((rec.get("edition"), rec.get("cpu")), rp) != rp:
                if _files.archive_file(p.folder / rp, rec["version"], rec.get("sha256")):
                    out.archived.append(rp)
                del state["files"][rp]
        # The checksum files and signatures that cover what's on disk now. An older one goes to
        # the archive with its version when nothing on disk needs it any more, or when this
        # release's file of the same name is about to replace it.
        names = sidecar_names(release)
        # Only those covering an image delivered now: when downloads stop (paused, cancelled,
        # failed), the images on disk are still the old ones, and so are their checksum files.
        got = {n for n, _ in out.downloaded}
        used = {a.checksums for a in release.assets if a.name in got and a.checksums}
        cache = {url: v for url, v in cache.items() if url in used}
        incoming = {names[url] for url in cache}
        incoming |= {names[a.signature] for a in release.assets
                     if a.signs == "checksums" and a.checksums in cache and a.signature in names}
        fresh = {a.version or release.version for a in release.assets}
        old_versions = {rec.get("version") for rec in state["files"].values()} | fresh
        for name, version in list(state.get("sidecars", {}).items()):
            if version not in fresh and (version not in old_versions or name in incoming):
                if _files.archive_file(line_dir / name, version):
                    out.archived.append(f"{release.line}/{name}")
                del state["sidecars"][name]
        for url, (_sums, _status, path, sig) in cache.items():
            owner = next(a for a in release.assets if a.checksums == url)
            version = owner.version or release.version
            shutil.copyfile(path, line_dir / names[url])
            state.setdefault("sidecars", {})[names[url]] = version
            sig_url = owner.signature if owner.signs == "checksums" else ""
            if sig and sig_url:
                shutil.copyfile(sig, line_dir / names[sig_url])
                state["sidecars"][names[sig_url]] = version
        if not out.failed:
            state.update(channel=release.channel, version=release.version, key=release.key,
                         downloaded=today.isoformat())
        p.manifest[release.line] = state
        _apply_keep(p, settings, release.line, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _apply_keep(p, settings, line, out, ended=False):
    keep = _settings.keep_count(settings, p.eid, line, ended)
    arch = p.folder / line / _files.ARCHIVE
    if keep is None:
        if _files.archived_versions(arch) and not ended:
            out.note = (out.note + "; " if out.note else "") + "no keep count set (keeping every old version)"
        return
    stuck = []
    try:
        gone = _files.prune_archive(arch, keep, stuck=stuck)
    except OSError as e:                     # the download itself worked: never fail it for this
        _logs.LOG.warning(f"{p.eid}: applying the keep count to {arch} failed: {e}")
        gone, stuck = [], [("old versions", str(e))]
    if gone:
        out.note = ((out.note + "; " if out.note else "")
                    + f"removed old version(s) {', '.join(v for v, _ in gone)} "
                    + (f"(keeping the last {keep})" if keep else "(keeping no old versions)"))
    for version, problem in stuck:
        out.note = ((out.note + "; " if out.note else "")
                    + f"couldn't remove old version {version} ({problem}): trying again next run")


def _retire_line(p, settings, line, dry_run):
    """A release line that reached end of life: its current files go to its archive."""
    state = _manifest.channel_state(p.manifest, line)
    out = Outcome(p.eid, line, state.get("version", ""), note="end of life: moved to the archive")
    if dry_run:
        out.note = "end of life: would move to the archive"
        return out
    for rp, rec in state["files"].items():
        if _files.archive_file(p.folder / rp, rec.get("version") or "old", rec.get("sha256")):
            out.archived.append(rp)
    for name, version in state.get("sidecars", {}).items():
        if _files.archive_file(p.folder / line / name, version):
            out.archived.append(f"{line}/{name}")
    del p.manifest[line]
    # its last files are kept (keep_ended), unless the line has a keep count that says otherwise
    _apply_keep(p, settings, line, out, ended=True)
    return out


from . import (checks as _checks, download as _download, eol as _eol, files as _files,  # noqa: E402,F401
               folders as _folders, lists as _lists, lock as _lock, logs as _logs, manifest as _manifest,
               mirrors as _mirrors, net as _net, settings as _settings, sources as _sources)
