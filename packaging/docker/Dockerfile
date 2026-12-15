# SPDX-License-Identifier: GPL-3.0-or-later
# (after Emu Tracker 1.11.0's packaging/docker/Dockerfile, see docs/copied-from-emutracker.md)
# OS Tracker's command line in a container, for servers and NAS boxes (Unraid, Synology,
# TrueNAS, any Docker or Podman host). Run on a schedule; see packaging/docker/README.md.
#
#   docker build -f packaging/docker/Dockerfile -t ostracker .
#
# Folders:  /data    the collection (linux/, bsd/...)
#           /config  settings (ostracker/settings.json), the GitHub token file and the cache
FROM docker.io/library/python:3.12-slim

# The signature checkers: sqv (gpg for the old formats sqv refuses), signify for OpenBSD,
# openssl for OPNsense; ca-certificates for HTTPS
RUN apt-get update \
 && apt-get install -y --no-install-recommends sqv gpg signify-openbsd openssl ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY ostracker.py /app/
COPY src/ /app/src/
COPY definitions/ /app/definitions/
COPY packaging/docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 755 /usr/local/bin/entrypoint.sh

ENV PUID=1000 PGID=1000 UMASK=022 \
    XDG_CONFIG_HOME=/config XDG_CACHE_HOME=/config/cache HOME=/config \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
VOLUME ["/data", "/config"]

LABEL org.opencontainers.image.title="OS Tracker" \
      org.opencontainers.image.description="Downloads operating system images from their official sources, checks their checksums and signatures, and keeps an archive of old versions (command line)" \
      org.opencontainers.image.source="https://github.com/decimus476/ostracker" \
      org.opencontainers.image.licenses="GPL-3.0-or-later"

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
