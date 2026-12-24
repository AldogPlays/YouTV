# Deploy YouTV

Use the [source build](../README.md#run-it-with-docker-compose) with Docker Compose, or install the [standalone TrueNAS YAML](../deploy/truenas.yaml) once both release images are available. Both paths run one scheduler and one broadcaster. Jellyfin runs separately.

## Storage and network

Create two persistent directories or datasets on local storage. Use a filesystem that supports SQLite locking and relative symlinks. Give the configured numeric UID and GID access through the host permissions or dataset ACLs.

| Host path example | Container path | Access |
| --- | --- | --- |
| `/mnt/tank/apps/youtv/data` | `/app/data` | Scheduler writes the databases, media, artwork and schedules. Broadcaster reads only. |
| `/mnt/tank/apps/youtv/private` | `/app/private` | Scheduler only. Stores the administrator credentials, TLS keys and optional YouTube session and Discord webhook. |

Keep private storage outside the media directory and out of network shares. Leave room for temporary downloads, merges, databases and snapshots above the media budget. Use a dedicated unprivileged account. Only use `0:0` with rootless Docker when it maps to the unprivileged host owner.

Restrict traffic **before first boot**. Binding to a LAN address alone allows other devices on that network to connect. Use network rules that apply to Docker's published ports and verify them from another device.

| Port | Allow from | Purpose |
| --- | --- | --- |
| TCP 8410 | Trusted administrator devices | HTTPS setup and administration. The first visitor can create the account. |
| TCP 8409 | Jellyfin and trusted players | Unauthenticated HTTP streams, logos and guides |
| TCP 8411 | Internal Compose network only | Broadcaster control. Never publish this port. |

Do not forward these ports to the internet. The scheduler needs outbound access to discover and download videos. Jellyfin fetches uncached guide thumbnails from YouTube.

## TrueNAS

Use a Docker-based TrueNAS installation with [Custom App via YAML](https://www.truenas.com/docs/scale/24.10/scaleuireference/apps/installcustomappscreens/). The release workflow targets Linux x86-64. The template has no build context, local configuration file or required environment file.

1. Check the [releases](https://github.com/AldogPlays/YouTV/releases) and confirm both GHCR images are available to the NAS. Before the first publication, use the source build on a Docker host. A private package requires registry credentials.
2. Create the two datasets above. Replace both occurrences of `568:568` with the actual UID and GID if different. The sample account must have write access to both datasets.
3. In **Apps → Discover Apps → ⋮ → Install via YAML**, name the app `youtv` and paste [deploy/truenas.yaml](../deploy/truenas.yaml). Replace both instances of `192.168.1.50` with a static NAS IPv4 address. Update all three host paths. A missing path intentionally fails startup.
4. Replace both `latest` tags with the same published version for predictable upgrades. If changing host port 8409, also update `YOUTV_PORT`. Leave the container ports alone.
5. Install, open `https://NAS-IP:8410`, [verify the certificate](administration.md) and [set up Jellyfin](../README.md#watch-the-first-channel). No `channels.toml` is needed for a fresh installation.

## Docker Compose from source

Follow the [quick start](../README.md#run-it-with-docker-compose). For remote access, edit the copied `.env` before starting. For example, with the directories above and a matching account, use

```dotenv
YOUTV_ADDRESS=192.168.1.50
YOUTV_ADMIN_ADDRESS=192.168.1.50
YOUTV_USER=568:568
YOUTV_DATA=/mnt/tank/apps/youtv/data
YOUTV_PRIVATE=/mnt/tank/apps/youtv/private
```

The source stack keeps the read-only legacy TOML mount for upgrades. A fresh installation with the bundled file starts empty. If an old installation still relies on a custom TOML file, complete the [one-time import](operations.md) on the source host before migrating.

The default uses software transcoding when necessary. On a compatible Linux host, add `COMPOSE_FILE=compose.yaml:compose.vaapi.yaml` to `.env` for VA-API. Check that the broadcaster can access `/dev/dri/renderD128`. The scheduler needs no GPU.

## Check playback

Check the app logs in TrueNAS, or run `docker compose ps` and `docker compose logs --tail 40` from a source checkout. Wait for a channel to be on air. From the Jellyfin network, substitute the actual host and channel number.

```sh
curl -fsS http://192.168.1.50:8409/channels.m3u | head
curl -fsS http://192.168.1.50:8409/xmltv.xml | head -c 500
```

Open `http://192.168.1.50:8409/channel/101.m3u8` in VLC and check the picture against the guide. If Jellyfin runs in another container, its localhost points to itself. Use the reachable NAS address in both feed URLs.

## Upgrade, move or roll back

1. Record the current image tags or source revision. Stop both services before copying or snapshotting. Use **Stop** in TrueNAS or `docker compose stop`. Keep only one scheduler writing to a dataset.
2. Back up both datasets together. Protect the private backup separately. A configuration export alone cannot restore downloaded files, history or credentials.
3. For a move, copy the **contents** of both directories, preserving SQLite files, sidecars, numbered directories, both feed directories and relative symlinks including `current`. Keep channel numbers unchanged. Recheck ownership. Leave the source stopped and intact. Recreate the host settings without copying `.runtime` or the old `.env`.
4. In TrueNAS update both image tags together and redeploy. For a source build check out the desired revision and run `docker compose up -d --build --wait`. Review storage limits before enabling cleanup on an older library.
5. Verify sign-in, both feeds and playback before switching Jellyfin. Refresh guide data and retune. If the address changed, update both URLs.
6. To roll back, stop the new stack, restore the matching pre-upgrade datasets and start the previous pair of images or source revision. Changes since the snapshot will be lost if you restore over the current data.
