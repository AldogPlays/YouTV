# YouTV

YouTV downloads a small local pool with yt-dlp and publishes a continuous schedule and guide. ErsatzTV Next streams on demand. Jellyfin remains the player.

## Laptop

This NixOS checkout uses a rootless Docker user service. Run these commands in the checkout.

```sh
./compose-local ps
./compose-local logs --tail 30
./compose-local up -d --build --wait
```

Run `./compose-local exec scheduler python youtv.py --status` to inspect indexed counts, cache use and failed downloads.

The launcher selects the local Docker client and user socket. The daemon starts at user login. The laptop must be awake and on its configured LAN address. Check with `systemctl --user status youtv-docker`. The original temporary firewall exception is separate from Docker and may need restoring after a firewall reload or reboot. Restrict inbound TCP 8409 to the Jellyfin host. Keep the port private because the feeds are unauthenticated.

## Docker Compose or TrueNAS

1. Copy the checkout including the admin directory and Python modules. Copy .env.example to .env and set YOUTV_ADDRESS to the server's LAN IPv4 address. The default binds only to localhost.
2. Create separate YOUTV_DATA and YOUTV_PRIVATE directories owned by the scheduler user. See [HTTPS administration](docs/administration.md) before first boot. Set YOUTV_USER to the numeric UID:GID that owns it. The default is 1000:1000. Only use 0:0 with rootless Docker where that maps to the unprivileged daemon owner.
3. To migrate, stop the source stack with `./compose-local stop`. Copy the **contents** of the active YOUTV_DATA directory including SQLite files, schedules, media, download archives and sidecars to the new dataset. Preserve the channel numbers. Do not copy the laptop's .env or .runtime. Preserve relative symlinks, including current. Keep just one writer.
4. Run `docker compose up -d --build` from the project directory. Open [HTTPS administration](docs/administration.md) while the first lineup is being prepared. Check `docker compose ps` and `docker compose logs --tail 30`. On a host without a build service, build both images separately with Dockerfile and Dockerfile.broadcaster and set their image references in Compose.
5. After testing both feeds from the Jellyfin network, update the host in Jellyfin if the address changed. Leave the old dataset intact until playback is verified.

## First-run setup

Open the HTTPS administrator address (port 8410 by default) and create the household administrator. Review free space on the mounted data volume, choose a starting preset, then adjust the limits before saving. Zero bandwidth means unlimited. Existing Channel budgets are preserved. Skip YouTube sign-in for public videos. Create a Channel, preview a Creator or playlist and add it as a Source. Continue to Jellyfin when a Channel is on air. Use Setup to resume or reopen the Jellyfin instructions. Enter the broadcaster host as seen by Jellyfin before copying the feed URLs.

## Jellyfin

| Dashboard → Live TV | URL |
| --- | --- |
| M3U Tuner | `http://HOST:8409/channels.m3u` |
| XMLTV provider | `http://HOST:8409/xmltv.xml` |

Use the broadcaster's LAN address for HOST. Refresh guide data after a lineup change. Stable guide IDs are `youtv.101`, `youtv.102`, etc. For an independent playback check, open `http://HOST:8409/channel/101.m3u8` in VLC and confirm actual programme content.

## Channels and storage

In Channels → Branding, preview or remove a PNG logo (up to 512 × 512 pixels and 64 KiB after conversion). YouTV shows initials without a logo. Descriptions stay in YouTV. Groups appear in M3U and logos in both M3U and XMLTV. Jellyfin retrieves logos from the same private broadcaster address as the feeds. Refresh guide data after changes apply.

Channel settings include descriptions, groups and the validated PNG itself. Keep these fields in configuration backups. A logo adds up to 87,384 bytes of base64 text per Channel. The scheduler regenerates published copies when applying the lineup.

In Channels → Sources, search YouTube for Creators or playlists without a key or account. Browse shows up to 12 uploads or playlist videos. Use Playlists to explore a Creator’s collections. Individual videos are informational. Choose Add to preview the Source, then confirm with Add Source. If search fails, paste the Creator or playlist URL and choose Preview.

SQLite in the data directory owns the lineup. The first startup imports a custom [channels.toml](channels.toml) once. On a fresh dataset, a missing file or the unmodified bundled example starts an empty lineup. Existing installations with Catalogue entries, Source scans, numbered directories or a published lineup also import the bundled file. Keep the original Channel numbers to preserve Media pools, guide IDs and Airings.

A rejected migration leaves the existing data intact. Correct the reported conflict in the original file and the scheduler will retry. Once configuration is saved, changes to that file have no effect. Use unique whole Channel numbers from 1 to 9,007,199,254,740,991, names and public YouTube Creator or playlist URLs.

When upgrading with downloaded media, review and save storage in Setup or Settings before automatic cleanup begins. The scheduler checks capacity before admitting new files while review is pending.

| Setting | Default | Effect |
| --- | --- | --- |
| height | 1080 | Broadcast at 1080p or 720p. The shared library defaults to downloads up to 1080p. |
| freshness | 2 | New uploads start at this multiplier. The extra weight halves each week. Set to 1 for uniform weights. |
| cache_gib | 10 | Maximum retained video bytes per channel in GiB. Leave additional disk space for metadata and temporary download and merge files. |

Background transfers are limited to 5 MiB/s. Separate audio and video tracks merge into Matroska to avoid a second pass over large MP4 files.

By default, every 12 hours the scheduler checks public uploads and advances through older entries, using overlapping pages of 50. The first playable Episode puts a Channel on air. Filling continues in batches of up to 50 candidates per Channel per scheduler cycle, subject to download windows, eligibility, availability and storage limits. Set the target in Settings → Downloads (default 24 Unique programming hours). Downloads shows measured time for distinct playable Episodes. Guide repeats add no time. Once the target is met, regular Source refreshes try one recent and one older video per Channel. Indexing an entry does not establish that it can be played. Dates may be approximate until download. Private, age-restricted, members-only or region-blocked uploads may be absent or fail. The downloader can run signed out. Failed candidates normally retry after a day, or after 30 days for age restrictions.

Under Settings → Downloads, choose the Source interval, retry policy and download quality independently of broadcast targets. An optional UTC window controls when transfers can start, including across midnight. Active transfers finish normally. The total MiB/s limit is split equally among configured transfer slots, so idle slots leave bandwidth unused. Set it to zero for unlimited speed.

Each video ID has a single entry in catalogue.sqlite3 and at most one retained file in media/. A shared file counts in full toward each channel using it. Near capacity, older files stop getting new airings. Current and published programmes stay protected until their slots expire. Media leaves disk only when the last channel releases it. Reducing a budget below protected usage takes time to drain. The catalogue outlives the files.

Each numbered directory has its own history.sqlite3 recording scheduled starts regardless of viewing. A new Channel can start with one published Airing while the next Episode downloads. The guide expands to 24 hours when the second Episode arrives, the batch ends or the first Airing reaches its midpoint, whichever comes first. The scheduler extends the next 24 hours hourly, avoiding recent repeats and varying creators when possible. It prepares the playout and XMLTV guide in an inactive directory before switching the current symlink. Keep both feed directories. YouTube hosts the guide artwork, so Jellyfin needs network access to fetch uncached thumbnails.

## Operations

Dashboard → Notifications shows active incidents and the last 50 resolutions. Checks run every minute. Low content means less than the configured Unique programming hours target. A second failed download attempt counts as persistent. Settings → Discord alerts accepts an optional Discord webhook. Connecting sends current incidents, including affected Channel numbers. Delivery retries independently of playback. Disconnect to remove the secret from the private volume.

For immediate alerts when the entire scheduler process stops, use an external uptime monitor. The built-in monitor shares that process and reports gaps longer than two hours when it resumes.

Run these from the checkout. On this laptop use ./compose-local in place of docker compose.

```sh
docker compose exec scheduler python youtv.py --status
docker compose logs --tail 40 scheduler
docker compose up -d --build --force-recreate --wait
```

For a manual refresh, stop the scheduler, run `docker compose run --rm --no-deps scheduler python youtv.py --fetch`, then start the scheduler again. Only one scheduler may write the dataset. The watcher checks for saved changes every two seconds between scheduler passes. Check the administration banner for saved, pending, applied or failed changes. Failures retry automatically. Refresh Jellyfin guide data after a lineup change and select **Guide refreshed** to dismiss the reminder.

ErsatzTV Next v0.2.11 reads Channel definitions at startup. YouTV checks replacement feeds before switching, then routes new tunes to the new process. Existing HLS sessions keep their original target until retuned. Compatible streams can retain their source resolution. Retired processes exit after 90 seconds without requests. Keep the broadcaster control port 8411 private to the Compose network. The broadcaster needs only read access to the media dataset. See [the isolated broadcaster check](docs/broadcaster-test.md) for a real playback test.

The portable base Compose file uses software transcoding for incompatible streams. On this laptop .env selects compose.yaml and compose.vaapi.yaml with COMPOSE_FILE. The optional overlay maps /dev/dri/renderD128 for VA-API. Use it only on hosts with a suitable render device. The broadcaster copies compatible H.264 and AAC streams where possible. The scheduler does not need GPU access.

Run `nix develop -c make install-hooks` once per clone to enable local checks before commits and pushes. See [browser checks and screenshots](docs/agents/frontend.md) for admin UI work.

For local development on Linux, run `nix develop -c make check` with flakes enabled. See [local checks](docs/agents/testing.md) for individual commands and isolated playback tests. Without Nix, run `python3 -m unittest -v` with Python 3.11+ and OpenSSL for the offline suite.
