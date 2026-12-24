# Release images

For installation, see [Deploy YouTV](../docs/deployment.md). The standalone [TrueNAS template](truenas.yaml) consumes two images built from the same Git revision.

## Before publishing

1. Run `nix develop -c make check` and the [isolated playback test](../docs/broadcaster-test.md).
2. Run **Actions → Container images → Run workflow** on the candidate branch for a build without publishing. The workflow runs the offline tests, builds both Linux x86-64 images and boots the TrueNAS template with temporary storage on the runner.
3. To reproduce the container check locally, run these commands from the repository root on a Linux Docker host with ports 28409 and 28410 free.

```sh
docker build -t local/youtv-scheduler:latest .
docker build -f Dockerfile.broadcaster -t local/youtv-broadcaster:latest .
bash smoke/deployment.sh local/youtv
```

The script uses temporary directories and loopback ports. It checks HTTPS startup, SQLite, internal broadcaster health and mount isolation. It never pulls release images. For a full client test, follow the [Jellyfin smoke procedure](../smoke/README.md).

## Publish a stable version

Publish a GitHub Release with a tag in the form `v1.2.3`. The [workflow](../.github/workflows/images.yml) publishes versioned tags for both images before updating the two `latest` tags. Drafts, prereleases, manual runs and ordinary pushes do not publish packages. Use a new version for every stable release. Publishing an older stable version also moves `latest`.

The workflow uses the repository token with package write access. Check the workflow result and the visibility of **both** packages. For unauthenticated pulls, make both packages public in GitHub Packages and verify the versioned pulls from a signed-out host. See [GitHub's container registry guide](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry). Package visibility and repository visibility are separate settings.
