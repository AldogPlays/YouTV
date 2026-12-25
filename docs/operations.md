# Channels and storage

In Channels → Branding, preview or remove a PNG logo (up to 512 × 512 pixels and 64 KiB after conversion). YouTV shows initials without a logo. Descriptions stay in YouTV. Groups appear in M3U and logos in both M3U and XMLTV. Jellyfin retrieves logos from the same private broadcaster address as the feeds. Refresh guide data after changes apply.

Channel settings include descriptions, groups and the validated PNG itself. Keep these fields in configuration backups. A logo adds up to 87,384 bytes of base64 text per Channel. The scheduler regenerates published copies when applying the lineup.

In Channels → Sources, search YouTube for Creators or playlists without a key or account. Browse shows up to 12 uploads or playlist videos. Use Playlists to explore a Creator’s collections. Individual videos are informational. Choose Add to preview the Source, then confirm with Add Source. If search fails, paste the Creator or playlist URL and choose Preview.

SQLite in the data directory owns the lineup. The first startup imports a custom [channels.toml](../channels.toml) once. On a fresh dataset, a missing file or the unmodified bundled example starts an empty lineup. Existing installations with Catalogue entries, Source scans, numbered directories or a published lineup also import the bundled file. Keep the original Channel numbers to preserve Media pools, guide IDs and Airings.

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

Each numbered directory has its own history.sqlite3 recording scheduled starts regardless of viewing. A new Channel can start with one published Airing while the next Episode downloads. When a second Episode arrives, the first Airing reaches its midpoint or the batch ends, the scheduler extends the guide. While only one Episode is eligible or transfers are pending or active, it schedules through the next two hours, finishing the last Episode in full. This leaves later slots open for new arrivals, including after a restart. With at least two eligible Episodes and no pending or active downloads, it fills the next 24 hours. Already published Airings stay in place, including Reruns from an earlier release. Refresh Jellyfin guide data after the guide expands.

The scheduler extends the guide hourly, avoiding recent repeats and varying Creators when possible. It prepares the playout and XMLTV guide in an inactive directory before switching the current symlink. Keep both feed directories. YouTube hosts the guide artwork, so Jellyfin needs network access to fetch uncached thumbnails.

## Operations

Dashboard → Notifications shows active incidents and the last 50 resolutions. Checks run every minute. Low content means less than the configured Unique programming hours target. A second failed download attempt counts as persistent. Settings → Discord alerts accepts an optional Discord webhook. Connecting sends current incidents, including affected Channel numbers. Delivery retries independently of playback. Disconnect to remove the secret from the private volume.

For immediate alerts when the entire scheduler process stops, use an external uptime monitor. The built-in monitor shares that process and reports gaps longer than two hours when it resumes.

Run these from the checkout.

```sh
docker compose exec scheduler python youtv.py --status
docker compose logs --tail 40 scheduler
docker compose up -d --build --force-recreate --wait
```

For a manual refresh, stop the scheduler, run `docker compose run --rm --no-deps scheduler python youtv.py --fetch`, then start the scheduler again. Only one scheduler may write the dataset. The watcher checks for saved changes every two seconds between scheduler passes. Check the administration banner for saved, pending, applied or failed changes. Failures retry automatically. Refresh Jellyfin guide data after a lineup change and select **Guide refreshed** to dismiss the reminder.

ErsatzTV Next v0.2.11 reads Channel definitions at startup. YouTV checks replacement feeds before switching, then routes new tunes to the new process. Existing HLS sessions keep their original target until retuned. Compatible streams can retain their source resolution. Retired processes exit after 90 seconds without requests. Keep the broadcaster control port 8411 private to the Compose network. The broadcaster needs only read access to the media dataset. See [the isolated broadcaster check](broadcaster-test.md) for a real playback test.

The portable base Compose file uses software transcoding for incompatible streams. The optional overlay maps /dev/dri/renderD128 for VA-API. Use it only on hosts with a suitable render device. The broadcaster copies compatible H.264 and AAC streams where possible. The scheduler does not need GPU access.
