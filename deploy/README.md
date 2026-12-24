# Build and test images locally

For an existing release, follow the [installation guide](../docs/deployment.md). Building and testing a new version takes place on a Linux x86-64 Docker host. No hosted runner is required.

Run `nix develop -c make check` from the repository root. With loopback ports 28409 and 28410 available, build and boot the pair locally.

```sh
docker build -t local/youtv-scheduler:latest .
docker build -f Dockerfile.broadcaster -t local/youtv-broadcaster:latest .
bash smoke/deployment.sh local/youtv
```

The check uses disposable storage and verifies HTTPS startup, SQLite, internal broadcaster health and mount isolation. For real playback, follow the [broadcaster test](../docs/broadcaster-test.md) and [Jellyfin smoke procedure](../smoke/README.md).

## Optional manual publication

Publishing a GitHub release does not build or push images. To distribute a tested pair, choose a new version, sign in to the [container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) with package write access and run the following in Bash. Replace the example version before running.

```bash
set -e
version=v1.2.3
docker login ghcr.io
for service in scheduler broadcaster; do
  image="ghcr.io/aldogplays/youtv-$service:$version"
  docker tag "local/youtv-$service:latest" "$image"
  docker push "$image"
done
```

Verify both versioned tags from the deployment host before updating [truenas.yaml](truenas.yaml). Keep registry credentials outside the Compose file.
