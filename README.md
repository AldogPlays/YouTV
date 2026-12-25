# YouTV

YouTV turns YouTube creators and playlists into scheduled channels for **Jellyfin Live TV**. Pick a channel in the guide and join whatever’s playing. Everyone watching sees the same schedule.

[TrueNAS](docs/deployment.md#truenas) · [Docker Compose](#run-it-with-docker-compose) · [Administration](docs/administration.md) · [Storage and scheduling](docs/operations.md)

![YouTV showing six example channels in poster view](docs/images/channels.png)

## How it works

I designed YouTV to work with an existing Jellyfin server. Two containers handle the rest.

- The **scheduler** runs the web interface, keeps the current episode, the next one and a backup ready by default, and uses catalogue metadata to plan up to 24 hours ahead.
- The **broadcaster** uses ErsatzTV Next to stream the scheduled programme when someone tunes in.

Mix creators and playlists, give newer uploads more airtime and set download windows or storage limits. Videos shared across channels take up space only once. Public videos work without a YouTube account or API key.

## Install on TrueNAS

Use the [TrueNAS Compose file](deploy/truenas.yaml) with **Apps → Discover Apps → ⋮ → Install via YAML**. The [installation guide](docs/deployment.md#truenas) covers registry access, dataset permissions and the values to change before installing.

## Run it with Docker Compose

To build both images from source, start with Git and Docker Compose on Linux.

```sh
git clone https://github.com/AldogPlays/YouTV.git
cd YouTV
cp .env.example .env
mkdir -p data private
chmod 700 private
```

Set `YOUTV_USER` in `.env` to the owner of both directories. Use the numeric UID and GID from `id -u` and `id -g`, for example `1000:1000`.

Both ports default to localhost. For remote access, [configure LAN addresses and restrict access](docs/deployment.md#storage-and-network) before starting. The first visitor can claim the administrator account, and the playback feeds are unauthenticated.

```sh
docker compose up -d --build
docker compose ps
```

## Watch the first channel

1. Open [YouTV locally](https://127.0.0.1:8410) or use the server’s LAN address. [Verify the certificate](docs/administration.md), create the administrator account and choose storage limits.
2. In **Setup**, create a channel and add a creator or playlist. The channel can go on air as soon as the first video is ready.
3. Enter the server address Jellyfin can reach. Copy both URLs from **Setup** into **Jellyfin → Dashboard → Live TV** and refresh the guide.

For a server at `192.168.1.50`, the feeds are

| Jellyfin input | Example URL |
| --- | --- |
| M3U tuner | `http://192.168.1.50:8409/channels.m3u` |
| XMLTV guide provider | `http://192.168.1.50:8409/xmltv.xml` |

## Documentation

- [Upgrades, migration and rollback](docs/deployment.md#upgrade-move-or-roll-back)
- [Admin access and optional YouTube sign-in](docs/administration.md)
- [Channel settings, downloads and scheduling](docs/operations.md)
- [Local development](docs/agents/testing.md) · [Playback tests](smoke/README.md) · [Local image builds](deploy/README.md)
