# Deploy YouTV

Use the [source build](../README.md#run-it-with-docker-compose) with Docker Compose or install the [standalone TrueNAS YAML](../deploy/truenas.yaml). Both paths run one scheduler and one broadcaster. Jellyfin runs separately.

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

The [TrueNAS Compose file](../deploy/truenas.yaml) uses two prebuilt Linux x86-64 images pinned to `v0.1.1`. A fresh install needs no checkout, build service, `.env` or `channels.toml`.

1. Create the two datasets above. Give the app account write access to both. Restrict access to the two published ports before installing.
2. For private images, open **Apps → Configuration → Sign-in to a Docker registry → Add Registry → Other Registry**. Use `ghcr.io`, a GitHub username with access to both packages and a classic personal access token with `read:packages` as the password. Keep the token out of the YAML. See [TrueNAS registry setup](https://apps.truenas.com/getting-started/initial-setup/) and [GitHub registry authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).
3. Open **Apps → Discover Apps → ⋮ → Install via YAML**, name the app `youtv` and paste [deploy/truenas.yaml](../deploy/truenas.yaml). See [Installing Custom Apps](https://apps.truenas.com/managing-apps/installing-custom-apps/).
4. Replace both instances of `192.168.1.50` with the NAS LAN address. Replace `/mnt/tank/apps/youtv` in all three mounts and `568:568` in both services with the actual paths and UID:GID. Missing directories intentionally fail startup. If changing host port 8409, also update `YOUTV_PORT`.
5. Install, open `https://NAS-IP:8410`, [verify the certificate](administration.md) and [set up Jellyfin](../README.md#watch-the-first-channel).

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
