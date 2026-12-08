#!/usr/bin/env bash
set -euo pipefail
ip_smartconnect="$1"
revision_smartconnect="$2"
app_smartconnect=/srv/smartconnect
caddy_build=2.11.9
caddy_archive="caddy_${caddy_build}_linux_amd64.tar.gz"

export DEBIAN_FRONTEND=noninteractive
apt_web=(-o Acquire::http::Pipeline-Depth=0 -o Acquire::http::Timeout=15 -o Acquire::Retries=3)
apt-get "${apt_web[@]}" -o Acquire::Languages=none \
    -o Acquire::IndexTargets::deb::DEP-11::DefaultEnabled=false \
    -o Acquire::IndexTargets::deb::CNF::DefaultEnabled=false \
    -o APT::Update::Error-Mode=any -q update
apt-get "${apt_web[@]}" -qy install --no-install-recommends python3-venv postgresql ca-certificates curl

if ! id smartconnect >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$app_smartconnect" --shell /usr/sbin/nologin smartconnect
fi
install -d -o root -g root -m 0755 "$app_smartconnect"
tar -xzf /home/ubuntu/smartconnect-release.tar.gz -C "$app_smartconnect"
cd "$app_smartconnect"
printf '%s\n' "$revision_smartconnect" > DEPLOYED_REVISION
systemctl enable --now postgresql
if ! runuser -u postgres -- psql -Atqc "SELECT 1 FROM pg_roles WHERE rolname = 'smartconnect'" | grep -qx 1; then
    runuser -u postgres -- createuser smartconnect
fi
if ! runuser -u postgres -- psql -Atqc "SELECT 1 FROM pg_database WHERE datname = 'smartconnect'" | grep -qx 1; then
    runuser -u postgres -- createdb --owner=smartconnect smartconnect
fi
runuser -u postgres -- psql -q -c "ALTER SYSTEM SET listen_addresses = ''"
systemctl restart postgresql

python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt

env_smartconnect="$app_smartconnect/.env"
if [[ ! -f "$env_smartconnect" ]]; then
    install -o root -g smartconnect -m 0640 /dev/null "$env_smartconnect"
    python3 - "$ip_smartconnect" "$env_smartconnect" <<'PY'
import secrets
import sys
from pathlib import Path

ip, filename = sys.argv[1:]
settings = {
    "APP_ENV": "production",
    "DJANGO_DEBUG": "0",
    "DJANGO_ALLOWED_HOSTS": ip,
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
    "JWT_SIGNING_KEY": secrets.token_urlsafe(48),
    "PROJECT_AUTHORS": '"Harold Concha"',
    "POSTGRES_HOST": "/var/run/postgresql",
    "POSTGRES_DB": "smartconnect",
    "POSTGRES_USER": "smartconnect",
    "POSTGRES_PASSWORD": "",
    "POSTGRES_SSLMODE": "disable",
    "DEMO_PASSWORD": secrets.token_urlsafe(18),
    "DEMO_READER_KEY": secrets.token_urlsafe(32),
}
Path(filename).write_text("".join(f"{key}={value}\n" for key, value in settings.items()))
PY
fi

runuser -u smartconnect -- .venv/bin/python manage.py check --deploy --fail-level WARNING
runuser -u smartconnect -- .venv/bin/python manage.py migrate --noinput
runuser -u smartconnect -- .venv/bin/python manage.py seed_demo --confirmar-demo

cat > /etc/systemd/system/smartconnect.service <<'UNIT'
[Unit]
Description=SmartConnect Django API
After=network-online.target postgresql.service
Wants=network-online.target
Requires=postgresql.service

[Service]
User=smartconnect
Group=smartconnect
WorkingDirectory=/srv/smartconnect
ExecStart=/srv/smartconnect/.venv/bin/gunicorn --no-control-socket --workers 1 --threads 4 --bind 127.0.0.1:8000 smartconnect.wsgi:application
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict

[Install]
WantedBy=multi-user.target
UNIT

caddy_tmp="$(mktemp -d)"
trap 'rm -rf "$caddy_tmp"' EXIT
curl --fail --silent --show-error --location --retry 3 --max-time 60 "https://github.com/caddyserver/caddy/releases/download/v${caddy_build}/${caddy_archive}" -o "$caddy_tmp/$caddy_archive"
(cd "$caddy_tmp" && printf '%s  %s\n' '5b8cb7faf8726a2028ad96a66e54e6e81e8f361bc6175e5d22bbd997cc5177fb' "$caddy_archive" | sha256sum -c - && tar -xzf "$caddy_archive" caddy && install -m 0755 caddy /usr/local/bin/caddy)
if ! id caddy >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/caddy --shell /usr/sbin/nologin caddy
fi
install -d -o caddy -g caddy -m 0750 /var/lib/caddy
install -d -m 0755 /etc/caddy
cat > /etc/caddy/Caddyfile <<CADDY
{
    default_sni $ip_smartconnect
}

https://$ip_smartconnect {
    tls force_automate {
        issuer acme https://acme-v02.api.letsencrypt.org/directory {
            profile shortlived
        }
    }
    request_body {
        max_size 64KB
    }
    reverse_proxy 127.0.0.1:8000
}
CADDY
cat > /etc/systemd/system/caddy.service <<'UNIT'
[Unit]
Description=Caddy TLS reverse proxy
After=network-online.target smartconnect.service
Wants=network-online.target
Requires=smartconnect.service

[Service]
User=caddy
Group=caddy
WorkingDirectory=/var/lib/caddy
StateDirectory=caddy
Environment=XDG_DATA_HOME=/var/lib/caddy
ConfigDirectory=caddy
ExecStart=/usr/local/bin/caddy run --config /etc/caddy/Caddyfile
ExecReload=/usr/local/bin/caddy reload --config /etc/caddy/Caddyfile
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
/usr/local/bin/caddy fmt --overwrite /etc/caddy/Caddyfile
/usr/local/bin/caddy validate --config /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable --now smartconnect caddy
systemctl is-active smartconnect caddy postgresql
