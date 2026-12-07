#!/usr/bin/env bash
# Run as root from a trusted, commit-pinned copy of deploy/.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]]
src=$(cd -- "$(dirname -- "$0")" && pwd)
base=/opt/epay123-new-api
id epay123-deploy >/dev/null
docker info >/dev/null
docker compose version >/dev/null
for cmd in curl openssl python3 flock visudo; do command -v "$cmd" >/dev/null; done
install -d -m 700 "$base" "$base/data" "$base/backups" "$base/certs" "$base/acme"
install -m 0644 "$src"/{docker-compose.yml,ingress-compose.yml,nginx.conf,release-signing.pem} "$base/"
install -m 0755 "$src/release.sh" /usr/local/sbin/epay123-release
install -m 0755 "$src/certificate.sh" /usr/local/sbin/epay123-certificate
if [[ ! -s "$base/.env" ]]; then
    printf 'SESSION_SECRET=%s\nCRYPTO_SECRET=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > "$base/.env"
fi
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf 'epay123-deploy ALL=(root) NOPASSWD: /usr/local/sbin/epay123-release\n' > "$tmp"
visudo -cf "$tmp"
install -m 0440 "$tmp" /etc/sudoers.d/epay123-deploy
install -m 0644 "$src"/epay123-certificate.{service,timer} /etc/systemd/system/
systemctl daemon-reload
echo 'Host ready. Configure the zone-scoped DNS token and run epay123-certificate after administrator initialization.'
