# OS Tracker in a container

The image `ghcr.io/decimus476/ostracker` runs OS Tracker's **command line** (no window): it
checks every system you follow, downloads anything new, checks its checksums and signatures,
archives the old versions and stops. Run it on a schedule (nightly, say) on a machine that's
always on. It works anywhere Docker or Podman does: Unraid, Synology, QNAP, TrueNAS, any Linux
server, Docker Desktop. Images are built for x86-64 and ARM64 (Raspberry Pi 4/5, ARM NAS boxes),
with every signature checker included (sqv, gpg, signify, openssl).

| Folder in the container | What to map there |
|---|---|
| `/data` | your collection (it holds `linux/`, `bsd/`...) |
| `/config` | OS Tracker's settings and cache (any empty folder); the settings are in `ostracker/settings.json` |

| Setting | |
|---|---|
| `PUID`, `PGID` | the user and group the files are written as (default 1000:1000; Unraid 99:100) |
| `OSTRACKER_GITHUB_TOKEN` | optional: only two systems come from GitHub, and 60 checks an hour without a token is usually plenty |
| `UMASK` | permissions of new files (default 022; Unraid 000) |
| `TZ` | your time zone (`Europe/London`; Unraid sets it for you). The mirrors near it are used when `ostracker mirror mode timezone` is chosen, and when GeoIP can't find you |

With no command, the container runs `ostracker update`. Anything after the image name is run
as an OS Tracker command instead: `list`, `follow`, `explain`, `verify`, `trim`... (see the
[main README](../../README.md#using-the-command-line)).

## 1. Choose what to follow

Each choice is one short run. For example, Debian's net installer and Fedora Workstation:

```sh
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker list
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker follow debian --edition netinst
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker follow fedora --edition workstation
```

`explain <id> --all` shows a system's channels and editions, and `explain` alone what the next
run would download. Until you follow something, a run without a command stops with a reminder
rather than doing nothing.

## 2. Run it on a schedule

### Unraid

1. Add the **ostracker** template: in the Unraid terminal,
   ```sh
   wget -O /boot/config/plugins/dockerMan/templates-user/ostracker.xml \
       https://raw.githubusercontent.com/decimus476/unraid-templates/main/templates/ostracker.xml
   ```
   then **Docker > Add Container**, choose **ostracker** under **Template**, set **Collection**
   (e.g. `/mnt/user/isos`) and apply. The container runs once and stops; leave its **Autostart**
   off.
2. Choose what to follow (step 1) in the Unraid terminal, with Unraid's settings:
   ```sh
   docker run --rm -v /mnt/user/isos:/data -v /mnt/user/appdata/ostracker:/config \
       -e PUID=99 -e PGID=100 -e UMASK=000 ghcr.io/decimus476/ostracker follow debian
   ```
3. Install the **User Scripts** plugin, add a script containing
   ```sh
   #!/bin/bash
   docker start -a ostracker
   ```
   and set its schedule to **Custom**: `0 4 * * *` (every night at 4 am). Its log shows what
   each run did; `ostracker.log` in the collection keeps a history.

To update the image: **Docker > Check for Updates**, or `docker pull ghcr.io/decimus476/ostracker`.

### Docker Compose (any host)

Edit the paths and IDs in [`compose.yaml`](compose.yaml), then:

```sh
docker compose run --rm ostracker follow debian      # step 1
docker compose run --rm ostracker                    # a normal run
```

and add the normal run to cron (`crontab -e`):

```
0 4 * * *  cd /path/to/compose-folder && docker compose pull -q && docker compose run --rm ostracker
```

### Plain `docker run` or Podman

```sh
docker run --rm -v /path/to/collection:/data -v /path/to/config:/config \
    -e PUID=1000 -e PGID=1000 ghcr.io/decimus476/ostracker
```

`podman run` takes the same arguments (add `:Z` to the volumes on SELinux systems such as
Fedora). Schedule it with cron as above, or with a systemd timer.

## Building the image yourself

```sh
docker build -f packaging/docker/Dockerfile -t ostracker .
```

GitHub Actions builds and tests it on every change, and publishes it for every release
(`.github/workflows/docker.yml`).
