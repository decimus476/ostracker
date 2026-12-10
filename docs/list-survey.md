# How the approved entries publish their images (survey of December 10, 2026)

Looked at for each entry: where the files are, how versions are found, the checksum, the
signature, and the newest release (for the 1-year rule). Used to plan the fetchers; once an
entry is in `definitions/os.json`, the list is the reference and its row here goes. What's left:
the entries left out and the import-only one.

| Entry | Where | Versions | Checksum | Signature | Newest | Fetcher |
|---|---|---|---|---|---|---|
| elementary OS | download page, links with a time token | name | **none found** | none | 8.1 (Feb 2026) | import only (link to its page), 0.5.0 |
| Void Linux | repo-default.voidlinux.org/live | folder `20250401/` | sha256sum.txt | sha256sum.sig (signify) | **2025-04-01** | left out: fails the 1-year rule |
| DragonFly BSD | mirror-master.dragonflybsd.org | name `6.4.2` | md5.txt | none | **2025-05-09** | left out: fails the 1-year rule |
