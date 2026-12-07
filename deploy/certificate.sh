#!/usr/bin/env bash
set -euo pipefail
umask 077
base=/opt/epay123-new-api
cd "$base"
exec 9>.certificate-lock
flock 9
[[ $(stat -c '%u:%a' dns.env) == 0:600 ]]
image=neilpang/acme.sh@sha256:a4970c06a7412a91216539ef5a4d92be86c0659a2f209ed4fd5d287cf3002585
acme() {
    docker run --rm --env-file "$base/dns.env" -v "$base/acme:/acme.sh" -v "$base/certs:/certs" "$image" "$@"
}
curl -q --noproxy '*' -fsS --max-time 8 http://127.0.0.1:3011/api/setup |
    python3 -c 'import json,sys; assert json.load(sys.stdin)["data"]["status"] is True'
if [[ ! -s certs/fullchain.pem ]]; then
    acme --issue --server letsencrypt --dns dns_cf --keylength ec-256 -d api.epay123.net || [[ $? == 2 ]]
    acme --install-cert -d api.epay123.net --ecc --key-file /certs/privkey.pem --fullchain-file /certs/fullchain.pem
else
    acme --cron --home /acme.sh
fi
openssl x509 -in certs/fullchain.pem -checkend 86400 -noout
docker compose -f ingress-compose.yml run --rm --no-deps nginx nginx -t
docker compose -f ingress-compose.yml up -d --no-build nginx
docker compose -f ingress-compose.yml exec -T nginx nginx -s reload
systemctl enable --now epay123-certificate.timer
