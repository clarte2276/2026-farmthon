#!/bin/bash
# Run as root after the scoped GCP ingress rule is active. Nothing serves app
# traffic on 80. Switch the public vhost only after verifying the actual cert.
set -euo pipefail
umask 022

domain=${PUBLIC_DOMAIN:-}
ip=${PUBLIC_IPV4:?Set PUBLIC_IPV4 to the current public IPv4 address}
target=${domain:-$ip}
/usr/bin/python3 - "$ip" <<'PY'
import ipaddress
import sys
ip = ipaddress.IPv4Address(sys.argv[1])
if not ip.is_global or ip.is_multicast:
    sys.exit("PUBLIC_IPV4 must be a publicly routable unicast IPv4 address")
PY
actual=$(/usr/bin/curl --noproxy '*' --fail --silent --show-error --max-time 4 \
  -H 'Metadata-Flavor: Google' \
  http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip)
[[ $actual == "$ip" ]] || { echo 'PUBLIC_IPV4 no longer matches this VM. Do not publish a stale address.' >&2; exit 1; }

certbot=/opt/planable-certbot/bin/certbot
webroot=/var/lib/planable-acme
live=/etc/letsencrypt/live/$target
site=/etc/nginx/sites-enabled/planable-public
bootstrap=/etc/nginx/sites-available/planable-public-acme
https=/etc/nginx/sites-available/planable-public-https
original=$(/usr/bin/readlink "$site")
[[ $original == "$bootstrap" || $original == "$https" ]] || { echo 'Unexpected public site configuration; refusing to overwrite.' >&2; exit 1; }

# Require the backend's explicit host check to pass before opening the proxy.
/usr/bin/curl --noproxy '*' --fail --silent --show-error --max-time 5 \
  -H "Host: $target" http://127.0.0.1:8000/health >/dev/null

trusted_cert() {
  if [[ -n "$domain" ]]; then
    /usr/bin/openssl verify -CApath /etc/ssl/certs -untrusted "$live/chain.pem" \
      -purpose sslserver -verify_hostname "$domain" "$live/cert.pem" >/dev/null 2>&1
  else
    /usr/bin/openssl verify -CApath /etc/ssl/certs -untrusted "$live/chain.pem" \
      -purpose sslserver -verify_ip "$ip" "$live/cert.pem" >/dev/null 2>&1
  fi
}

if ! trusted_cert; then
  if [[ -n "$domain" ]]; then
    args=(certonly --non-interactive --agree-tos --register-unsafely-without-email
      --webroot -w "$webroot" --cert-name "$domain" -d "$domain")
  else
    args=(certonly --non-interactive --agree-tos --register-unsafely-without-email
      --webroot -w "$webroot" --cert-name "$ip" --ip-address "$ip" --required-profile shortlived)
  fi
  # Avoid hitting production authorization failure limits while firewall/DNS is incomplete.
  "$certbot" "${args[@]}" --dry-run
  "$certbot" "${args[@]}"
  trusted_cert || { echo 'Certificate verification failed; the public application was not enabled.' >&2; exit 1; }
fi

candidate=$(/usr/bin/mktemp /etc/nginx/sites-available/.planable-public-https.XXXXXX)
trap '/usr/bin/rm -f -- "$candidate"' EXIT
/usr/bin/sed "s/@HOST@/$target/g" /etc/planable/nginx-https.conf.example > "$candidate"
/usr/bin/chmod 0644 "$candidate"
/usr/bin/mv -fT -- "$candidate" "$https"
/usr/bin/ln -sfnT -- "$https" "$site"

verify_proxy() {
  local attempt status
  for attempt in {1..10}; do
    if status=$(/usr/bin/curl --noproxy '*' --silent --max-time 3 --output /dev/null --write-out '%{http_code}' \
      --connect-to "$target:443:127.0.0.1:443" "https://$target/api/v1/meta/vouchers") && [[ $status == 200 ]]; then
      return 0
    fi
    /usr/bin/sleep 1
  done
  return 1
}

if ! /usr/sbin/nginx -t || ! /usr/bin/systemctl reload nginx || ! verify_proxy; then
  /usr/bin/ln -sfnT -- "$original" "$site"
  /usr/sbin/nginx -t && /usr/bin/systemctl reload nginx
  echo 'HTTPS proxy verification failed; restored previous listener.' >&2
  exit 1
fi

printf 'Trusted HTTPS and the reverse proxy verified locally: https://%s/\n' "$target"
printf 'Still verify this URL from a network outside the VM.\n'
