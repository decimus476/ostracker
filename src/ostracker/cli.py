# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The OS Tracker authors
"""The command line: ostracker <command> ...

    folder [PATH]                      show or set the main download folder
    cpu [TYPE ...]                     show or set the CPU types to download (x86-64 arm64 riscv64)
    list                               the list, with what you follow
    follow ID [--edition E ...] [--channel C ...] [--line L ...] [--drop-line L ...]
    unfollow ID
    keep [ID/LINE N|all|default]       how many old versions a release line keeps (none: show them)
    keep ID N|all|default              ... an entry's lines without a count of their own
    keep default N|all                 ... a line without a count of its own
    keep ended yes|no                  a line past its end of life keeps its last files
    frequency ID every|weekly|monthly|quarterly     how often a rolling build is downloaded
    mirror mode official|geoip|timezone|region CONTINENT|manual   how mirrors are chosen
    mirror slow MB/s|off                            switch servers when a download crawls
    mirror [ID [HOST|official]] [--test]            a system's mirrors, or your pick for it
    explain [ID ...]                   what an update would download, without downloading
    update [ID ...] [--dry-run]        download what's new for followed entries
    verify [ID ...]                    check every downloaded file against its recorded checksum
    trim [ID ...] [--dry-run]          apply the keep counts to the old versions now
    delete ID [PATH ...] [--all]       list an entry's files, or delete some or all of them
"""
import argparse
import contextlib
import re
import sys


def _entries():
    entries, problems = _lists.load()
    for msg in problems:
        print(f"  (list: {msg}: left out)", file=sys.stderr)
    return entries


def _pick(entries, ids, settings):
    """The entries named (all followed ones if none); exits on an unknown id."""
    if not ids:
        return [(eid, entries[eid]) for eid in settings["follow"] if eid in entries]
    unknown = [i for i in ids if i not in entries]
    if unknown:
        sys.exit(f"Not in the list: {', '.join(unknown)} (see: ostracker list)")
    return [(i, entries[i]) for i in ids]


def cmd_folder(args, settings):
    if args.kind:
        return _kind_folder(args, settings)
    if args.default or args.move or args.leave:
        sys.exit("--default, --move and --leave go with --kind")
    if args.path is None:
        print(settings.get("root") or "No download folder chosen yet: ostracker folder <path>")
        for kind, own in sorted((settings.get("folders") or {}).items()):
            print(f"  {_lists.KINDS.get(kind, kind)}: {own}")
        return 0
    path = _folders.Path(args.path).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    settings["root"] = str(path)
    _settings.save_settings(settings)
    print(f"Download folder: {path}")
    return 0


def _kind_folder(args, settings):
    """folder --kind K [PATH | --default] [--move | --leave]: a kind's own folder."""
    kind, own = args.kind, settings.setdefault("folders", {})
    if args.path is None and not args.default:
        where = own.get(kind)
        print(where or f"{_lists.KINDS[kind]}: in the main folder (no folder of its own)")
        return 0
    if args.path is not None and args.default:
        sys.exit("Give a folder or --default, not both")
    if args.move and args.leave:
        sys.exit("--move or --leave, not both")
    try:
        root = _folders.main_folder(settings)
    except _folders.NoFolder as e:
        sys.exit(f"{e}")
    old = _folders.kind_folder(root, settings, kind).resolve()
    new = (root / kind if args.default else _folders.Path(args.path).expanduser()).resolve()
    if new == old:
        print(f"{_lists.KINDS[kind]} is already in {new}")
        return 0
    if new == root.resolve() or new.is_relative_to(old) or old.is_relative_to(new):
        sys.exit(f"{new} is the main folder, or it and {old} are inside one another: choose another folder")
    have = _collection.kind_entries(root, settings, kind)
    if have and not (args.move or args.leave):
        sys.exit(f"{old} holds {len(have)} entry folder(s) ({', '.join(f.name for f in have)}).\n"
                 "Add --move to move them to the new folder, or --leave to leave them where they are\n"
                 "(left there, they're no longer updated, verified or trimmed).")
    if have and args.move:
        try:
            _collection.move_kind(root, settings, kind, new)
        except _lock.FolderBusy as err:
            sys.exit(f"{err}")
        except (OSError, FileExistsError) as err:
            sys.exit(f"Nothing more was moved: {err}")
    new.mkdir(parents=True, exist_ok=True)
    if new == (root / kind).resolve():
        own.pop(kind, None)
    else:
        own[kind] = str(new)
    _settings.save_settings(settings)
    print(f"{_lists.KINDS[kind]}: {new}")
    return 0


def cmd_cpu(args, settings):
    if args.types:
        bad = [c for c in args.types if c not in _lists.CPU_TYPES]
        if bad:
            sys.exit(f"Unknown CPU type: {', '.join(bad)} (choose from {', '.join(_lists.CPU_TYPES)})")
        settings["cpu"] = list(dict.fromkeys(args.types))
        _settings.save_settings(settings)
    print("CPU types: " + ", ".join(settings["cpu"]))
    return 0


def cmd_list(args, settings):
    entries = _entries()
    for kind, kname in _lists.KINDS.items():
        for section, sname in _lists.SECTIONS.items():
            rows = [(eid, e) for eid, e in entries.items() if e["kind"] == kind and e["section"] == section]
            if not rows:
                continue
            print(f"\n{kname}: {sname}")
            for eid, e in sorted(rows, key=lambda r: r[1]["name"].lower()):
                f = settings["follow"].get(eid)
                mark = "*" if f else " "
                extra = ""
                if f:
                    newest = "; newest" if _process.NEWEST in (f.get("lines") or []) else ""
                    extra = f"  (following: {', '.join(f.get('channels') or [])}; {', '.join(f.get('editions') or [])}{newest})"
                print(f"  {mark} {eid:<14} {e['name']}{extra}")
    print("\n* = followed.  Editions and channels: ostracker explain <id> --all")
    return 0


def _choosable(e):
    """Whether an entry's releases are chosen one by one: only with end-of-life dates (Ubuntu
    24.04, Debian 13). Without them a "release line" is often just the version, and following
    one would stop at it: those follow the newest release, whatever it's called."""
    return bool(e.get("eol")) and "stable" in e["channels"]


def _supported_lines(eid, e, settings, f):
    """The supported release lines an entry has now (looked up at its source, as following
    every one would), or None if they can't be found."""
    temp = dict(settings, follow=dict(settings["follow"]))
    temp["follow"][eid] = {**f, "channels": ["stable"], "lines": None}
    try:
        p = _process.plan(eid, e, temp, settings.get("root") or ".")
    except Exception:
        return None
    return [r.line for r, _ in p.releases if r.channel == "stable"] or None


def cmd_follow(args, settings):
    entries = _entries()
    (eid, e), = _pick(entries, [args.id], settings)
    new = eid not in settings["follow"]
    if new and "unverified" in e:
        _confirm_unverified(e, args.yes)
    f = settings["follow"].get(eid) or {"channels": [_lists.first_channel(e)],
                                        "editions": [_lists.main_edition(e)], "lines": None}
    if args.channel:
        bad = [c for c in args.channel if c not in e["channels"]]
        if bad:
            sys.exit(f"{e['name']} has no {', '.join(bad)} channel (it has {', '.join(e['channels'])})")
        f["channels"] = list(dict.fromkeys(args.channel))
    if args.edition:
        ids = [ed["id"] for ed in e["editions"]]
        bad = [x for x in args.edition if x not in ids]
        if bad:
            sys.exit(f"{e['name']} has no edition {', '.join(bad)}. Its editions: {', '.join(ids)}")
        f["editions"] = list(dict.fromkeys(args.edition))
    if args.line and _process.NEWEST in args.line and not _choosable(e):
        sys.exit(f"{e['name']} already follows its newest release: Newest is for systems whose releases"
                 " you choose (Ubuntu, Debian, Fedora...).")
    lines = f.get("lines")
    note = ""
    if args.line and "all" in args.line:      # every supported release, new ones too
        lines = None
    elif args.line:                           # added to those followed (or the first ones chosen)
        lines = list(dict.fromkeys((lines or []) + args.line))
    elif new and _choosable(e) and "stable" in f["channels"] and not args.drop_line:
        lines = _ask_lines(e, _supported_lines(eid, e, settings, f))    # none chosen for you
    if args.drop_line:
        if lines is None:
            lines = _supported_lines(eid, e, settings, f)
            if lines is None:
                sys.exit(f"Couldn't look up {e['name']}'s releases. Name the ones to follow with --line.")
        lines = [ln for ln in lines if ln not in args.drop_line]
        if not lines and f["channels"] == ["stable"]:
            sys.exit(f"That leaves no releases of {e['name']} to follow. To stop: ostracker unfollow {eid}")
    f["lines"] = lines
    settings["follow"][eid] = f
    _settings.save_settings(settings)
    if lines is not None:
        what = "releases " + ", ".join("Newest" if ln == _process.NEWEST else ln for ln in lines)
    else:
        what = "every supported release, new ones too" if _choosable(e) else "the newest release"
    print(f"Following {e['name']}: {', '.join(f['channels'])} channel, editions {', '.join(f['editions'])}, {what}.{note}")
    if lines is not None:
        print("Add a release with  --line N, drop one with  --drop-line N  (--line newest: the newest release,"
              " moving on by itself; --line all: every supported one, new ones too).")
    return 0


def _confirm_unverified(e, yes):
    """Following a NOT VERIFIED system (SteamOS) asks first."""
    u = e["unverified"]
    print(f"NOT VERIFIED: {u['why']}\n  Official download: {u['download']}\n  Valve's page: {u['page']}")
    if yes:
        return
    if not sys.stdin.isatty():
        sys.exit(f"To follow {e['name']} anyway, add --yes.")
    try:
        answer = input(f"Follow {e['name']} anyway? [y/N] ").strip().lower()
    except EOFError:
        answer = ""
    if answer not in ("y", "yes"):
        sys.exit("Not followed.")


def _ask_lines(e, supported):
    """Which of an entry's supported releases to follow, asked (following doesn't choose them
    for you). A list of lines, or None for every supported one, new ones too."""
    if not supported:
        sys.exit(f"Couldn't look up {e['name']}'s releases. Name the ones to follow with --line.")
    if not sys.stdin.isatty():
        sys.exit(f"{e['name']}'s supported releases: {', '.join(supported)}. Choose with --line "
                 f"(repeat for more; --line newest = the newest, moving on by itself; "
                 f"--line all = every supported one, new ones too).")
    print(f"{e['name']}'s supported releases:")
    for i, ln in enumerate(supported, 1):
        print(f"  {i}) {ln}")
    while True:
        try:
            answer = input("Follow which? Numbers or names, separated by spaces or commas ('newest' = the "
                           "newest, moving on by itself; 'all' = every supported one, new ones too): ").strip()
        except EOFError:
            answer = ""
        if not answer:
            sys.exit("Nothing followed.")
        words = [w for w in re.split(r"[\s,]+", answer) if w]
        if any(w.lower() == "all" for w in words):
            return None
        chosen = []
        for w in words:
            if w.lower() == _process.NEWEST:
                chosen.append(_process.NEWEST)
            elif w.isdigit() and 1 <= int(w) <= len(supported):
                chosen.append(supported[int(w) - 1])
            elif w in supported:
                chosen.append(w)
            else:
                print(f"  {w} isn't one of them.")
                break
        else:
            return list(dict.fromkeys(chosen))


def cmd_unfollow(args, settings):
    if settings["follow"].pop(args.id, None) is None:
        sys.exit(f"You don't follow {args.id}.")
    _settings.save_settings(settings)
    print(f"No longer following {args.id}. Its files stay where they are.")
    return 0


def _versions(n):
    return "every old version" if n is None else "no old versions" if n == 0 else f"the last {n} old version(s)"


def cmd_keep(args, settings):
    if args.line is None:
        print(f"A release line without a count of its own keeps {_versions(settings.get('keep_default'))}"
              "  (ostracker keep default N|all)")
        print("A line past its end of life keeps its last files: "
              + ("yes" if settings.get("keep_ended", True) else "no, the keep count applies")
              + "  (ostracker keep ended yes|no)")
        for line, n in sorted(settings["keep"].items()):
            print(f"  {line}: {_versions(n)}")
        return 0
    if args.count is None:
        sys.exit("Give a count too, e.g.  ostracker keep debian/13 3")
    if args.line == "ended":
        if args.count not in ("yes", "no"):
            sys.exit("ostracker keep ended yes|no")
        settings["keep_ended"] = args.count == "yes"
        _settings.save_settings(settings)
        print("A release line past its end of life " + ("keeps its last files." if args.count == "yes"
              else "follows the keep count like any other (0: its files are deleted)."))
        return 0
    if args.line == "default":
        if args.count != "all" and not args.count.isdigit():
            sys.exit("The count is a number (0 = keep no old versions), or all.")
        settings["keep_default"] = None if args.count == "all" else int(args.count)
        _settings.save_settings(settings)
        print(f"A release line without a count of its own keeps {_versions(settings['keep_default'])}. "
              "(Applied on the next update.)")
        return 0
    if "/" not in args.line:                  # a whole entry: its lines without a count of their own
        (eid, e), = _pick(_entries(), [args.line], settings)
        args.line = eid
    if args.count == "default":
        settings["keep"].pop(args.line, None)
        what = f"what lines without a count of their own keep: {_versions(settings.get('keep_default'))}"
    elif args.count == "all":
        settings["keep"][args.line] = None
        what = "every old version"
    else:
        if not args.count.isdigit():
            sys.exit("The count is a number (0 = keep no old versions), all, or default.")
        settings["keep"][args.line] = int(args.count)
        what = f"the last {args.count} old version(s)"
    _settings.save_settings(settings)
    who = args.line if "/" in args.line else f"{args.line} (its lines without a count of their own)"
    print(f"{who} keeps {what}. (Applied on the next update.)")
    return 0


def cmd_frequency(args, settings):
    settings["frequency"][args.id] = args.how
    _settings.save_settings(settings)
    print(f"{args.id}: a new rolling build is downloaded {args.how if args.how != 'every' else 'every time there is one'}.")
    return 0


MODE_NAMES = {"official": "official (each project's own address, as always)",
              "geoip": "GeoIP (automatic: the fastest mirror near where your internet address is)",
              "timezone": "time zone (automatic: the fastest mirror near your time zone's city; nothing sent anywhere)",
              "region": "region (automatic: the fastest mirror in the region you chose)",
              "manual": "manual (your pick per system; without one, the official server)"}
MODES_HELP = "official|geoip|timezone|region CONTINENT|manual"


def cmd_mirror(args, settings):
    if args.id == "slow":
        if args.choice:
            if args.choice == "off":
                settings["mirror_min_speed"] = None
            else:
                try:
                    value = float(args.choice)
                except ValueError:
                    value = -1
                if not 0 < value <= 10_000:
                    sys.exit("Give a speed in MB/s (2, or 0.5) or off.")
                settings["mirror_min_speed"] = value
            _settings.save_settings(settings)
        limit = _mirrors.min_speed(settings)
        print("Switching servers when a download crawls: "
              + (f"below {limit / 1e6:g} MB/s for {_mirrors.SLOW_WINDOW} s" if limit else "off"))
        typical = _mirrors.typical_download_speed()
        if typical:
            print(f"  Your recent downloads: typically {typical / 1e6:.1f} MB/s.")
        print("  Pick something well below your connection's speed (a quarter of it is a good start).\n"
              "  Set too high, every download switches servers, then finishes from the fastest it\n"
              f"  found (after {_mirrors.SLOW_SWITCHES} others): a slow server never stops a download.")
        return 0
    if args.id == "mode":
        if args.choice:
            if args.choice not in _mirrors.MODES:
                sys.exit(f"Give one of: {MODES_HELP}")
            if args.choice == "region":
                region = (args.extra or "").upper()
                if region not in _mirrors.CONTINENTS:
                    sys.exit("Give the region too: " + ", ".join(f"{k} ({v})" for k, v in _mirrors.CONTINENTS.items()
                                                                if k != "AN"))
                settings["mirror_region"] = region
            settings["mirror_mode"] = args.choice
            _settings.save_settings(settings)
        mode = _mirrors.mirror_mode(settings)
        print(f"Mirrors: {MODE_NAMES[mode]}")
        if mode == "region":
            print(f"  Region: {_mirrors.CONTINENTS.get(_mirrors.mirror_region(settings), 'not known')}")
        elif mode in ("geoip", "timezone"):
            place = _mirrors.find_location(settings, fresh=bool(args.choice), online=mode == "geoip")
            if place:
                print(f"  You: {place[0]:.2f}, {place[1]:.2f}, from {place[2]}"
                      + (f", {_mirrors.CONTINENTS.get(_mirrors.continent_of(place[3]), '')}" if place[3] else ""))
            else:
                print("  Where you are isn't known (set TZ for the time zone): the official servers are used.")
        return 0
    entries = _entries()
    if not args.id:
        mode = _mirrors.mirror_mode(settings)
        print(f"Mirrors: {MODE_NAMES[mode]}.  Change with: ostracker mirror mode {MODES_HELP}\n")
        for eid, e in entries.items():
            if _mirrors.entry_mirrors(e):
                mark = "*" if eid in settings["follow"] else " "
                host, how = _mirrors.in_use(eid, e, settings)
                print(f"  {mark} {eid:<20} {len(_mirrors.entry_mirrors(e)):>3} mirrors   {host or '-'} ({how})")
        print("\n* = followed.  A system's mirrors: ostracker mirror <id>")
        return 0
    (eid, e), = _pick(entries, [args.id], settings)
    if not _mirrors.entry_mirrors(e):
        sys.exit(f"{e['name']} has no mirrors in the list: its images come from its own servers.")
    if args.choice:
        choice = args.choice.lower()
        if choice != _mirrors.OFFICIAL and not _mirrors.mirror_base(e, choice):
            sys.exit(f"{e['name']} has no mirror {choice}. See them with: ostracker mirror {eid}")
        settings.setdefault("mirror", {})[eid] = choice
        _settings.save_settings(settings)
        print(f"{e['name']}: {choice} picked.")
        if _mirrors.mirror_mode(settings) != "manual":
            print("  Picks are used in manual mode: ostracker mirror mode manual")
    if args.test:
        try:
            url = _mirrors.probe_link(eid, e, settings)
        except RuntimeError as err:
            sys.exit(str(err).capitalize())
        print(f"Timing {len(_mirrors.entry_mirrors(e)) + 1} servers with {url.rsplit('/', 1)[-1]}...", flush=True)
        _mirrors.measure_speeds(eid, e, url)
    host, how = _mirrors.in_use(eid, e, settings)
    print(f"{e['name']}: {host or '-'} ({how}); mirrors: {MODE_NAMES[_mirrors.mirror_mode(settings)].split(' (')[0]}")
    print("  Images only: checksum files and signatures always come from the official server.")
    speeds = _mirrors.saved_speeds(eid)
    times = speeds.get("times") or {}
    pick = _mirrors.mirror_pick(settings, eid)

    def ms(t):
        return "no answer" if t is None else f"{t * 1000:.0f} ms"
    print(f"\n  {'>' if pick == _mirrors.OFFICIAL else ' '} {_mirrors.official_label(e)}"
          + (f"   {ms(times.get(_mirrors.OFFICIAL))}" if times else ""))
    for continent, rows in _mirrors.mirror_groups(e, settings, times):
        print(f"\n  {continent}")
        for h, country, t in rows:
            print(f"  {'>' if h == pick else ' '} {h:<40} {country}   {ms(t) if times else ''}")
    when = speeds.get("when", "")[:16].replace("T", " ")
    print(f"\n> = your pick.  " + (f"Speeds from {when} UTC; time again with --test." if times else
                                    "Time them with: ostracker mirror " + eid + " --test"))
    return 0


def _human(n):
    return _files.human(n) if n else "size unknown"


def cmd_explain(args, settings):
    entries = _entries()
    chosen = _pick(entries, args.ids, settings)
    if not chosen:
        print("You don't follow anything yet. Start with e.g.  ostracker follow debian")
        return 0
    root = settings.get("root") or "."
    for eid, e in chosen:
        temp = dict(settings, follow=dict(settings["follow"]))
        if eid not in temp["follow"] or args.all:
            temp["follow"][eid] = {"channels": list(e["channels"]) if args.all else [_lists.first_channel(e)],
                                   "editions": [ed["id"] for ed in e["editions"]] if args.all
                                   else (settings["follow"].get(eid) or {}).get("editions") or [_lists.main_edition(e)],
                                   "lines": None}
        p = _process.plan(eid, e, temp, root)
        note = "" if eid in settings["follow"] else "  (not followed: showing what following it would mean)"
        print(f"\n{e['name']} ({eid}){note}")
        for channel, msg in p.errors:
            print(f"  {channel}: PROBLEM: {msg}")
        for r, wanted in p.releases:
            end = _eol.end_of_life(e, r.line, r.version) if r.channel == "stable" else None
            support = f", supported until {end}" if end else ""
            print(f"  {r.line} ({r.channel}): {r.version}{support}")
            need = {a.name for a in _process.todo(p, r, wanted)}
            for a in wanted:
                check = "checksum " + ("from the feed" if not a.checksums else "file")
                weak = a.digest.split(":", 1)[0] if a.digest else (
                    "md5" if re.search(r"md5", a.checksums.rsplit("/", 1)[-1], re.I) else "")
                if weak in _process.WEAK:
                    check = weak.upper() + " only"
                check += ", signature" if a.signature or (a.checksums and a.signs == "inline") else ", no signature"
                if not a.digest and not a.checksums and "unverified" in e:
                    check = f"NOT VERIFIED: {e['name']} publishes no checksum"
                state = "download" if a.name in need else "have"
                print(f"    [{state:<8}] {a.name}  ({a.edition}, {a.cpu}, {_human(a.size)}; {check})")
            if not wanted:
                print("    (no files for the followed editions and CPU types)")
        for r, due in p.waiting:
            print(f"  {r.line}: {r.version} is out; next rolling download due {due}")
        for line in p.ended:
            print(f"  {line}: end of life; its files would move to the archive")
        if _process.NEWEST in (temp["follow"][eid].get("lines") or []):
            print(f"  Newest: {p.newest or 'nothing ready yet'}")
            for line, missing in p.newest_waiting:
                print(f"  {line}: waiting for {', '.join(missing)}")
        if args.all:
            print("  Editions: " + ", ".join(f"{ed['id']}{' (main)' if ed.get('main') else ''}" for ed in e["editions"]))
            print("  Channels: " + ", ".join(e["channels"]))
    return 0


def cmd_update(args, settings):
    try:
        root = _folders.main_folder(settings, args.dir)
    except _folders.NoFolder as e:
        sys.exit(str(e))
    entries = _entries()
    chosen = _pick(entries, args.ids, settings)
    if not chosen:
        print("You don't follow anything yet. Start with e.g.  ostracker follow debian")
        return 0
    _logs.setup_log(root)
    _tokens.load_github_token()
    if args.no_progress:
        _download.PROGRESS["enabled"] = False
    failed = False
    for eid, e in chosen:
        if eid not in settings["follow"]:
            print(f"\n{e['name']}: not followed (ostracker follow {eid})")
            continue
        print(f"\n{e['name']}")
        p = _process.plan(eid, e, settings, root)
        for channel, msg in p.errors:
            print(f"  {channel}: PROBLEM: {msg}")
            failed = True
        try:
            outcomes = _process.run(p, settings, root, dry_run=args.dry_run)
        except _lock.FolderBusy as err:
            sys.exit(str(err))
        for o in outcomes:
            got = sum(n for _, n in o.downloaded)
            parts = []
            if o.downloaded:
                parts.append(f"downloaded {len(o.downloaded)} file(s), {_files.human(got)}")
            if o.archived:
                parts.append(f"archived {len(o.archived)} old file(s)")
            if o.note:
                parts.append(o.note)
            print(f"  {o.line}: {o.version}: " + ("; ".join(parts) or "nothing to do"))
            for name, msg in o.failed:
                print(f"    FAILED {name}: {msg}")
                failed = True
        for r, due in p.waiting:
            print(f"  {r.line}: {r.version} is out; next rolling download due {due}")
    return 1 if failed else 0


def _on_disk(args, settings):
    """(root, [(kind, id, folder, name)]) for the entry folders named (all if none)."""
    try:
        root = _folders.main_folder(settings, getattr(args, "dir", None))
    except _folders.NoFolder as e:
        sys.exit(str(e))
    entries, _ = _lists.load()
    found = _collection.entry_folders(root, settings)
    if args.ids:
        unknown = [i for i in args.ids if i not in {eid for _, eid, _ in found}]
        if unknown:
            sys.exit(f"No downloaded files for: {', '.join(unknown)}")
        found = [f for f in found if f[1] in args.ids]
    return root, [(kind, eid, folder, entries.get(eid, {}).get("name", eid)) for kind, eid, folder in found]


def cmd_verify(args, settings):
    root, found = _on_disk(args, settings)
    if not found:
        print("Nothing downloaded yet.")
        return 0
    totals = {}
    for _kind, eid, folder, name in found:
        print(f"\n{name} ({eid})")

        def each(c):
            if c.state != _collection.OK or args.all:
                print(f"  {c.state.upper():<11} {c.path}")
        checks = _collection.verify_folder(folder, each)
        for c in checks:
            totals[c.state] = totals.get(c.state, 0) + 1
        good = sum(c.state == _collection.OK for c in checks)
        print(f"  {good} of {len(checks)} file(s) ok")
    print("\nIn all: " + ", ".join(f"{n} {state}" for state, n in sorted(totals.items())))
    bad = totals.get(_collection.CHANGED, 0) + totals.get(_collection.MISSING, 0)
    if bad:
        print("CHANGED = not the file that was downloaded (damaged, or replaced). MISSING = recorded but gone.\n"
              "To get a current file again, delete it (ostracker delete ID PATH) and run ostracker update.")
    return 1 if bad else 0


def cmd_trim(args, settings):
    root, found = _on_disk(args, settings)
    total = 0
    unset = []
    try:
        with (contextlib.nullcontext() if args.dry_run else _lock.COLLECTION_LOCK.hold(root)):
            for _kind, eid, folder, name in found:
                gone = _collection.trim_folder(eid, folder, settings, dry_run=args.dry_run)
                for line, version, size in gone:
                    verb = "would remove" if args.dry_run else "removed"
                    print(f"{name} {line}: {verb} {version} ({_files.human(size)})")
                    total += size
                unset += [f"{eid}/{line}" for line in _collection.lines_without_keep(eid, folder, settings)]
    except _lock.FolderBusy as err:
        sys.exit(str(err))
    print(("Would free " if args.dry_run else "Freed ") + _files.human(total) if total else "Nothing to remove.")
    if unset:
        print("No keep count set (every old version is kept): " + ", ".join(unset)
              + "\nSet one with e.g.  ostracker keep " + unset[0] + " 2")
    return 0


def cmd_delete(args, settings):
    root, found = _on_disk(argparse.Namespace(ids=[args.id], dir=args.dir), settings)
    (_kind, eid, folder, name), = found
    listing = _delete.stored_files(folder)
    if not args.paths and not args.all:
        for line, files in listing.current:
            print(f"\n{line}: current")
            for f in files:
                print(f"  {f.path}  ({_files.human(f.size)})")
        for version, files in listing.older:
            print(f"\n{version}: archived")
            for f in files:
                print(f"  {f.path}  ({_files.human(f.size)})")
        print(f"\n{name}: {len(listing.files)} file(s), {_files.human(listing.size)}."
              f"\nDelete one:  ostracker delete {eid} PATH     everything:  ostracker delete {eid} --all")
        return 0
    if args.all and args.paths:
        sys.exit("Give file paths or --all, not both.")
    if args.all:
        picked = listing.files
        if not picked:
            print(f"{name} has no files to delete.")
            return 0
        what = f"all {len(picked)} file(s) of {name} ({_files.human(listing.size)})"
    else:
        picked = [_delete.find(folder, p) for p in args.paths]
        missing = [p for p, f in zip(args.paths, picked) if f is None]
        if missing:
            sys.exit("Not one of its files: " + ", ".join(missing) + f"  (see: ostracker delete {eid})")
        what = f"{len(picked)} file(s) ({_files.human(sum(f.size for f in picked))})"
    if not args.yes:
        if not sys.stdin.isatty():
            sys.exit("Add --yes to delete without being asked (there's no keyboard to ask on).")
        if input(f"Delete {what}? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing deleted.")
            return 0
    try:
        if args.all:
            _delete.delete_all(root, folder)
        else:
            for p in args.paths:
                _delete.delete_file(root, folder, p)
    except _lock.FolderBusy as err:
        sys.exit(str(err))
    print(f"Deleted {what}.")
    if eid in settings["follow"] and any(not f.archived for f in picked):
        print(f"You still follow {name}, so the next update downloads its current files again"
              f" (ostracker unfollow {eid} to stop that).")
    return 0


def main(argv=None):
    _net_prefer_ipv4()
    ap = argparse.ArgumentParser(prog="ostracker", description="Downloads operating system images "
                                 "from their official sources and keeps an archive of old versions.")
    ap.add_argument("--version", action="version", version=f"OS Tracker {_version()}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")
    s = sub.add_parser("folder", help="show or set the main download folder, or a kind's own folder",
                       description="With --kind: a folder of that kind's own (linux, bsd...), "
                       "instead of <main folder>/<kind>.")
    s.add_argument("path", nargs="?")
    s.add_argument("--kind", choices=list(_lists.KINDS), help="set this kind's own folder")
    s.add_argument("--default", action="store_true", help="with --kind: back to <main folder>/<kind>")
    s.add_argument("--move", action="store_true", help="with --kind: move what's downloaded there")
    s.add_argument("--leave", action="store_true", help="with --kind: leave what's downloaded where it is")
    s = sub.add_parser("cpu", help="show or set the CPU types to download")
    s.add_argument("types", nargs="*", metavar="TYPE")
    sub.add_parser("list", help="the list of systems, with what you follow")
    s = sub.add_parser("follow", help="follow an entry (or change how)")
    s.add_argument("id")
    s.add_argument("--edition", action="append", help="an edition to download (repeat for more)")
    s.add_argument("--channel", action="append", choices=_lists.CHANNELS, help="stable, testing or rolling")
    s.add_argument("--line", action="append", help="follow this release too (repeat; 'newest' = the newest release, moving on by itself;"
                                                          " 'all' = every supported one, new ones too)")
    s.add_argument("--drop-line", action="append", metavar="LINE", help="stop following this release (repeat)")
    s.add_argument("--yes", action="store_true", help="follow a NOT VERIFIED system (SteamOS) without asking")
    s = sub.add_parser("unfollow", help="stop following an entry (its files stay)")
    s.add_argument("id")
    s = sub.add_parser("keep", help="how many old versions a release line keeps")
    s.add_argument("line", metavar="ID/LINE|ID|default|ended", nargs="?")
    s.add_argument("count", metavar="N|all|default|yes|no", nargs="?")
    s = sub.add_parser("frequency", help="how often a rolling build is downloaded")
    s.add_argument("id")
    s.add_argument("how", choices=list(_settings.FREQUENCIES))
    s = sub.add_parser("mirror", help="where images come from (mirrors)",
                       description="ostracker mirror mode official|geoip|timezone|region CONTINENT|manual: "
                       "how mirrors are chosen. ostracker mirror slow MB/s|off: switch servers when a download crawls. "
                       "ostracker mirror ID: its mirrors by continent, fastest first. "
                       "ostracker mirror ID HOST|official: your pick (used in manual mode).")
    s.add_argument("id", nargs="?", metavar="ID|mode")
    s.add_argument("choice", nargs="?", metavar="HOST|official|MODE|MB/s")
    s.add_argument("extra", nargs="?", metavar="CONTINENT", help="with mode region: EU, NA, SA, AS, OC or AF")
    s.add_argument("--test", action="store_true", help="time every mirror of it now")
    s = sub.add_parser("explain", help="what an update would download, without downloading")
    s.add_argument("ids", nargs="*", metavar="ID")
    s.add_argument("--all", action="store_true", help="every channel and edition the entry has")
    s.add_argument("--verbose", action="store_true", help="show every web request")
    s = sub.add_parser("update", help="download what's new for followed entries")
    s.add_argument("ids", nargs="*", metavar="ID")
    s.add_argument("--dry-run", action="store_true", help="only say what would be done")
    s.add_argument("--dir", help="the main download folder for this run")
    s.add_argument("--no-progress", action="store_true", help="no progress bars (for logs)")
    s.add_argument("--verbose", action="store_true", help="show every web request")
    s = sub.add_parser("verify", help="check every downloaded file against its recorded checksum")
    s.add_argument("ids", nargs="*", metavar="ID")
    s.add_argument("--all", action="store_true", help="list the good files too")
    s.add_argument("--dir", help="the main download folder for this run")
    s = sub.add_parser("trim", help="apply the keep counts to the old versions now")
    s.add_argument("ids", nargs="*", metavar="ID")
    s.add_argument("--dry-run", action="store_true", help="only say what would be removed")
    s.add_argument("--dir", help="the main download folder for this run")
    s = sub.add_parser("delete", help="list an entry's files, or delete some or all of them")
    s.add_argument("id")
    s.add_argument("paths", nargs="*", metavar="PATH", help="as the listing shows them")
    s.add_argument("--all", action="store_true", help="every file of the entry, old versions too")
    s.add_argument("--yes", action="store_true", help="don't ask first")
    s.add_argument("--dir", help="the main download folder for this run")
    args = ap.parse_args(argv)
    _net.VERBOSE["on"] = bool(getattr(args, "verbose", False))
    settings = _settings.load_settings()
    handler = {"folder": cmd_folder, "cpu": cmd_cpu, "list": cmd_list, "follow": cmd_follow,
               "unfollow": cmd_unfollow, "keep": cmd_keep, "frequency": cmd_frequency,
               "mirror": cmd_mirror,
               "explain": cmd_explain, "update": cmd_update, "verify": cmd_verify, "trim": cmd_trim,
               "delete": cmd_delete}[args.command]
    return handler(args, settings)


def _version():
    from . import __version__
    return __version__


def _net_prefer_ipv4():
    """Python can stall on networks with a broken IPv6 route; IPv4 addresses are tried first."""
    import socket
    real = socket.getaddrinfo

    def ipv4_first(*a, **k):
        return sorted(real(*a, **k), key=lambda r: r[0] != socket.AF_INET)
    if getattr(socket.getaddrinfo, "__name__", "") != "ipv4_first":
        socket.getaddrinfo = ipv4_first


from . import (net as _net, collection as _collection, delete as _delete, download as _download, eol as _eol, files as _files, folders as _folders,  # noqa: E402,F401
               lists as _lists, lock as _lock, logs as _logs, mirrors as _mirrors, process as _process, settings as _settings,
               tokens as _tokens)
