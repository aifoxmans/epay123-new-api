#!/usr/bin/env bash
# Root-owned entry point. Only a signed release from the pinned repository is accepted.
set -Eeuo pipefail
umask 077
[[ $EUID == 0 && $# == 1 && $1 =~ ^[a-f0-9]{40}$ ]] || exit 2
commit=$1
base=/opt/epay123-new-api
cd "$base"
exec 9>.release-lock
flock 9
repo=ghcr.io/aifoxmans/epay123-new-api
url="https://github.com/aifoxmans/epay123-new-api/releases/download/deploy-$commit"
stage=$(mktemp -d "$base/.release.XXXXXX")
trap 'rm -f "$stage"/{manifest.json,manifest.sig,image.tar.gz,speeds,fields}; rmdir "$stage"' EXIT

# Only a node-local, explicitly configured proxy is eligible. Measure on the actual artifact.
routes=(direct)
if [[ -s proxy-url ]]; then routes+=(proxy); fi
download() {
    local route=$1; shift
    local -a args=(--noproxy '*')
    if [[ $route == proxy ]]; then args=(--noproxy '' --proxy "$(cat proxy-url)"); fi
    curl -q --silent --fail --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 5 "${args[@]}" "$@" 2>/dev/null
}
for route in "${routes[@]}"; do
    speed=$(download "$route" --max-time 12 --range 0-524287 --output /dev/null \
        --write-out '%{speed_download}' "$url/image.tar.gz") || speed=0
    printf '%s %s\n' "$speed" "$route" >> "$stage/speeds"
done
mapfile -t routes < <(LC_ALL=C sort -k1,1nr "$stage/speeds" | awk '{print $2}')
fetch_file() {
    local file=$1 limit=$2 route
    for route in "${routes[@]}"; do
        if download "$route" --max-time "$limit" --speed-limit 32768 --speed-time 20 \
            --output "$stage/$file" "$url/$file"; then return 0; fi
    done
    echo "Release download failed: $file" >&2
    return 1
}
fetch_file manifest.json 25
fetch_file manifest.sig 25
openssl dgst -sha256 -verify release-signing.pem -signature "$stage/manifest.sig" "$stage/manifest.json"
python3 - "$stage/manifest.json" "$commit" > "$stage/fields" <<'PY'
import json,re,sys
with open(sys.argv[1]) as file:
    m=json.load(file)
if m['commit']!=sys.argv[2] or not all(re.fullmatch('sha256:[0-9a-f]{64}',m[k]) for k in ('digest','config')) or not re.fullmatch('[0-9a-f]{64}',m['archive']):
    raise ValueError('Invalid signed release metadata')
print(m['digest'],m['config'],m['archive'])
PY
read -r digest config archive < "$stage/fields"
tag="$repo:$commit"
valid_image() {
    local image_id revision
    image_id=$(docker image inspect --format '{{.Id}}' "$1" 2>/dev/null) || return 1
    revision=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$1") || return 1
    [[ ( $image_id == "$config" || $image_id == "$digest" ) && $revision == "$commit" ]]
}
if ! valid_image "$tag"; then
    if [[ ${routes[0]} == direct ]] && timeout 80 docker pull "$repo@$digest" && valid_image "$repo@$digest"; then
        docker tag "$repo@$digest" "$tag"
    else
        fetch_file image.tar.gz 240
        printf '%s  %s\n' "$archive" "$stage/image.tar.gz" | sha256sum -c -
        docker load -i "$stage/image.tar.gz"
    fi
fi
valid_image "$tag"
compose() { APP_IMAGE="$1" docker compose -f docker-compose.yml "${@:2}"; }
compose "$tag" config --quiet
previous=''
if [[ -s current ]]; then previous=$(cat current); [[ $previous =~ ^[a-f0-9]{40}$ ]]; fi
if [[ $previous == "$commit" ]]; then
    compose "$tag" up -d --no-build --pull never --wait --wait-timeout 120
    exit 0
fi
backup=''
if [[ -n $previous ]]; then
    backup=$(mktemp -d "$base/backups/$previous.XXXXXX")
    compose "$repo:$previous" stop new-api
    if ! tar -czf "$backup/state.tar.gz" data .env docker-compose.yml current; then
        compose "$repo:$previous" up -d --no-build --pull never
        exit 1
    fi
fi
rollback() {
    trap - ERR
    compose "$tag" stop new-api
    if [[ -n $backup ]]; then
        mv data "$backup/failed-data"
        tar -xzf "$backup/state.tar.gz"
        compose "$repo:$previous" up -d --no-build --pull never --wait --wait-timeout 120
    fi
    exit 1
}
trap rollback ERR
compose "$tag" up -d --no-build --pull never --wait --wait-timeout 120
curl -q --noproxy '*' -fsS --max-time 8 http://127.0.0.1:3011/api/status |
    python3 -c 'import json,sys; assert json.load(sys.stdin)["success"] is True'
printf '%s\n' "$commit" > current.new
mv current.new current
trap - ERR
