# Check automatic broadcaster updates

Run from the repository root with Docker, FFmpeg, ffprobe and Python. Use an isolated temporary directory and two unused loopback ports. The container reads synthetic files only. The test publishes new schedules into that directory, so never point it at household data.

```sh
set -eu
fixture=$(mktemp -d)
chmod 755 "$fixture"
ffmpeg -loglevel error -f lavfi -i testsrc2=size=320x180:rate=24 \
  -f lavfi -i sine=frequency=440 -t 30 -c:v mpeg4 -c:a aac "$fixture/source.mp4"
docker build -f Dockerfile.broadcaster -t youtv-broadcaster-test .
id=$(docker run --rm -d --init --tmpfs /tmp --user 1000:1000 \
  -p 127.0.0.1:28514:8409 -p 127.0.0.1:28515:8411 \
  -v "$fixture:$fixture:ro" youtv-broadcaster-test "$fixture")
trap 'docker stop "$id"' EXIT
sleep 2
YOUTV_TEST_DATA="$fixture" YOUTV_TEST_FEED=http://127.0.0.1:28514 \
  YOUTV_BROADCASTER=127.0.0.1:28515 PYTHONPATH=src python3 -m unittest -v tests.test_broadcaster
```

The MPEG-4 input forces transcoding. The test checks both feeds after a name, group, logo URL and target change, compares published Airing times, measures old and new HLS streams with ffprobe and verifies playback after a rejected guide. Client buffering, a real Jellyfin guide refresh, hardware acceleration and host ACLs require separate verification.
