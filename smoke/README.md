# First playback with a disposable Jellyfin server

Run from the repository root with Docker Compose supporting `!override` (2.24.4 or later). Use a new project name and unused loopback ports. This overlay replaces the scheduler mounts, omits legacy configuration and substitutes a simulated yt-dlp executable. The production images still run the scheduler, FFmpeg, supervisor and ErsatzTV Next. Named volumes belong only to this project. The one-shot permissions service prepares them for UID and GID 1000 with mode 0750. The broadcaster has read-only access to the media dataset and no access to the credentials volume.

```sh
export YOUTV_USER=1000:1000 YOUTV_ADMIN_PORT=28410 YOUTV_PORT=28409
export YOUTV_ADMIN_ADDRESS=127.0.0.1 YOUTV_ADDRESS=127.0.0.1
project="youtv-smoke-$$"
smoke_compose() {
    docker compose --env-file /dev/null -p "$project" -f compose.yaml -f smoke/compose.yaml "$@"
}
smoke_compose run --rm permissions
smoke_compose up -d --build scheduler broadcaster jellyfin
```

1. Visit `https://127.0.0.1:28410` and create a disposable administrator. Review storage and lower the reserve if needed for the test volume. Skip YouTube sign-in. Create Channel 101 named Kitchen. Preview an individual video URL and verify the validation message. Reload Setup and verify the empty Channel remains editable.
2. Disable Kitchen temporarily so both Episodes enter its first schedule together. Preview and add `https://www.youtube.com/playlist?list=PLRed` and `https://www.youtube.com/playlist?list=PLBlue`, then enable Kitchen. Without restarting, wait for two playable Episodes and continue to Jellyfin. Both are 30-second H.264/AAC clips with a solid colour matching the title. For a single-Source first tune, leave Kitchen enabled and add just one playlist.
3. Open `http://127.0.0.1:28096`, complete Jellyfin setup with a disposable account and add the M3U tuner and XMLTV provider in Dashboard → Live TV. Use `http://broadcaster:8409/channels.m3u` and `http://broadcaster:8409/xmltv.xml` **inside Compose**. The wizard’s default URLs instead use the host’s published port 28409. Refresh Guide Data and tune Kitchen. Watch for at least 45 seconds and confirm the colour changes as the guide advances.
4. Save the guide with `curl -fsS http://127.0.0.1:28409/xmltv.xml > /tmp/youtv-before-$$.xml`. While tuned, rename Kitchen and create another Channel with `https://www.youtube.com/playlist?list=PLfailed`. This playlist previews but fails during indexing. Confirm Kitchen keeps playing and the other Channel stays out of both feeds.
5. Run `smoke_compose restart scheduler broadcaster`. Sign in again and confirm the edit survived. Compare overlapping future programme start, stop, title and Channel ID with the saved XMLTV. Expired Airings may disappear. Refresh the Jellyfin guide and retune. Verify the picture agrees with the current title, allowing for player buffering. A stack restart requires a new tune.
6. Remove only this disposable project with `smoke_compose down -v`. Do not use this overlay or its synthetic downloader with production data.

## Observed 2026-12-23

Rootless Docker, Linux named volumes, Jellyfin 12.4.0 and ErsatzTV Next v0.2.11. The isolated HTTPS setup used the normal administrator requests. A separate WebKit run exercised the wizard at 1240 and 360 pixels. No YouTube account or API key was used.

Jellyfin imported Kitchen and its alternating guide. Sampling the decoded Jellyfin MPEG-TS response at one frame per second gave 6 blue, 30 red and 24 blue frames on one tune. The edit and second Source failure occurred during playback. After restarting the scheduler and broadcaster, all 2,880 overlapping programme entries matched and only youtv.101 was published. Refreshing the guide updated the name to Kitchen TV without changing the Jellyfin Channel ID. Reusing the previous playback session returned a finite response. Opening a fresh playback session yielded 5 red and 11 blue samples across the next scheduled transition. No uninterrupted playback across a restart is implied.

This checks non-root volume permissions on Linux. Actual TrueNAS ACLs, hardware acceleration and authenticated YouTube access were outside this run.
