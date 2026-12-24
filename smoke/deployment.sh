#!/usr/bin/env bash
# Boot the release YAML with disposable host paths and local images only.
set -euo pipefail
prefix=${1:-ghcr.io/aldogplays/youtv}
work=$(mktemp -d)
stack() {
    docker compose --env-file /dev/null -f "$work/compose.yaml" -p "youtv-check-$$" "$@"
}
cleanup() {
    stack down
    docker run --rm --pull never --user 0:0 -v "$work:/fixture" "$prefix-scheduler:latest" \
        chown -R --reference=/fixture /fixture/data /fixture/private
    rm -rf -- "$work"
}
sed -e "s|ghcr.io/aldogplays/youtv-\(.*\):v[0-9.]*$|$prefix-\1:latest|" \
    -e "s|/mnt/tank/apps/youtv/|$work/|g" \
    -e 's/192.168.1.50:8410:/127.0.0.1:28410:/' \
    -e 's/192.168.1.50:8409:/127.0.0.1:28409:/' deploy/truenas.yaml > "$work/compose.yaml"
mkdir "$work/data" "$work/private"
trap cleanup EXIT
docker run --rm --pull never --user 0:0 -v "$work:/fixture" "$prefix-scheduler:latest" \
    chown 568:568 /fixture/data /fixture/private
stack up --pull never --wait --wait-timeout 90
stack exec -T scheduler python -c '
from pathlib import Path
from urllib.request import urlopen
import ssl
assert not Path("channels.toml").exists()
assert Path("private/cert.pem").is_file()
assert Path("data/catalogue.sqlite3").is_file()
assert urlopen("http://broadcaster:8411/health", timeout=5).status == 204
assert urlopen("https://localhost:8410/", context=ssl._create_unverified_context(), timeout=5).status == 200
'
stack exec -T broadcaster python3.13 -c '
import os
assert os.statvfs("/app/data").f_flag & os.ST_RDONLY
assert not os.path.ismount("/app/private")
'
