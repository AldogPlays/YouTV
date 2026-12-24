# YouTV

I built YouTV because I wanted to turn on the TV, pick a channel, and catch whatever was already playing. I like the videos in my YouTube subscriptions. I just don't always want to spend the first ten minutes choosing one.

With YouTV, I put creators and playlists together into channels and watch them in **Jellyfin Live TV**. Everyone in the house gets the same schedule. If I tune in halfway through a video, that's where I join it.

[Docker Compose](#run-it-with-docker-compose) · [TrueNAS](docs/deployment.md#truenas) · [Administration](docs/administration.md) · [Storage and scheduling](docs/operations.md)

![YouTV Channels showing a sample lineup in poster view](docs/images/channels.png)

## How it works

I use two containers alongside my existing Jellyfin server.

- The **scheduler** runs the web UI, downloads videos with yt-dlp, and builds a rolling 24-hour guide. I can give newer uploads more airtime, set download windows, and cap how much disk space each channel uses.
- The **broadcaster** uses ErsatzTV Next to stream the scheduled programme when someone tunes in. It only needs read access to the media.

If I add the same video to two channels, YouTV stores one copy. I can start with public videos without a YouTube account or API key.

## Run it with Docker Compose

For a fresh install on Linux, I use Git and Docker with the Compose plugin. This builds both images from source.

```sh
git clone https://github.com/AldogPlays/YouTV.git
cd YouTV
cp .env.example .env
mkdir -p data private
chmod 700 private
```

I set `YOUTV_USER` in `.env` to the numeric owner of those directories (`id -u` and `id -g`, separated by a colon). The default is `1000:1000`. Both ports listen on localhost by default.

**For a NAS or another machine**, I [set the LAN addresses and restrict access](docs/deployment.md) before starting. Anyone who reaches setup first can claim the administrator account. The playback feeds have no login.

```sh
docker compose up -d --build
docker compose ps
```

## Watch the first channel

1. I open [YouTV on localhost](https://127.0.0.1:8410) or use the server's LAN address. On first boot I [verify the self-signed certificate](docs/administration.md), create the administrator account, and choose storage limits.
2. In **Setup**, I create a channel and add a creator or playlist. Once the first video is playable, I can tune in while the rest of the library fills.
3. I enter the address Jellyfin can reach in **Setup** and copy both URLs into **Jellyfin → Dashboard → Live TV**. For a server at `192.168.1.50`, I use these values.

   | Jellyfin input | Example URL |
   | --- | --- |
   | M3U tuner | `http://192.168.1.50:8409/channels.m3u` |
   | XMLTV guide provider | `http://192.168.1.50:8409/xmltv.xml` |

4. I refresh guide data in Jellyfin and open **Live TV**. I refresh again whenever I change the lineup.

## More details

- [Installation, TrueNAS, upgrades and migration](docs/deployment.md)
- [Admin access and optional YouTube sign-in](docs/administration.md)
- [Channel settings, downloads, scheduling and troubleshooting](docs/operations.md)
- [Local development and tests](docs/agents/testing.md) · [Jellyfin playback test](smoke/README.md) · [Release images](deploy/README.md)

I keep the application in [src/](src/), the web UI in [src/admin/](src/admin/), and the offline suite in [tests/](tests/). I run `nix develop -c make check` before shipping changes.
