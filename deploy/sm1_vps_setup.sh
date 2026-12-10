#!/usr/bin/env bash
# SM1 collector setup for a fresh Ubuntu 24.04 VPS (e.g. Hetzner). Run as root:
#   curl -fsSL https://raw.githubusercontent.com/Bbbruces/Crypto-AI/sm1/data-foundation/deploy/sm1_vps_setup.sh | bash
# Safe to re-run: it updates the code and restarts the service; the database is never touched.
# Read-only towards Hyperliquid (public info endpoints, no keys, no orders).
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Bbbruces/Crypto-AI.git}"
BRANCH="${BRANCH:-sm1/data-foundation}"
APP_USER=sm1
APP_DIR=/home/$APP_USER/Crypto-AI
PY="$APP_DIR/.venv/bin/python"

[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
export DEBIAN_FRONTEND=noninteractive

echo "== packages"
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip git sqlite3 ufw unattended-upgrades >/dev/null
timedatectl set-timezone UTC || true

echo "== firewall (SSH only; the collector needs no inbound ports)"
ufw allow OpenSSH >/dev/null
ufw --force enable >/dev/null

echo "== user and code"
id "$APP_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$APP_USER"
if [ -d "$APP_DIR/.git" ]; then
  sudo -u "$APP_USER" git -C "$APP_DIR" fetch -q origin "$BRANCH"
  sudo -u "$APP_USER" git -C "$APP_DIR" checkout -q "$BRANCH"
  sudo -u "$APP_USER" git -C "$APP_DIR" merge -q --ff-only "origin/$BRANCH"
else
  sudo -u "$APP_USER" git clone -q --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
echo "code at $(sudo -u "$APP_USER" git -C "$APP_DIR" rev-parse --short HEAD)"

echo "== python environment"
[ -x "$PY" ] || sudo -u "$APP_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$PY" -m pip install -q --upgrade pip
if ! sudo -u "$APP_USER" "$PY" -m pip install -q -r "$APP_DIR/requirements-lock.txt"; then
  echo "pinned versions not available for this Python, installing compatible ones"
  sudo -u "$APP_USER" "$PY" -m pip install -q "numpy>=1.26" "pandas>=2.1" "pytest>=8"
fi
sudo -u "$APP_USER" "$PY" -m pip install -q -e "$APP_DIR" --no-deps

echo "== tests"
(cd "$APP_DIR" && sudo -u "$APP_USER" "$PY" -m pytest -q -p no:cacheprovider tests/smart_money)

echo "== database"
(cd "$APP_DIR" && sudo -u "$APP_USER" "$PY" -m crypto_ai.smart_money init-db)

echo "== services"
cat > /etc/systemd/system/sm1-collect.service <<UNIT
[Unit]
Description=Smart Money Engine SM1 collector (read-only Hyperliquid data)
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
ExecStart=$PY -m crypto_ai.smart_money collect
Restart=always
RestartSec=30
# SIGINT = KeyboardInterrupt: the collector saves its state and exits cleanly
KillSignal=SIGINT
TimeoutStopSec=90
Nice=5

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/sm1-quality.service <<UNIT
[Unit]
Description=Smart Money Engine SM1 daily data-quality report

[Service]
Type=oneshot
User=$APP_USER
WorkingDirectory=$APP_DIR
ExecStart=$PY -m crypto_ai.smart_money quality
UNIT

cat > /etc/systemd/system/sm1-quality.timer <<UNIT
[Unit]
Description=Daily SM1 data-quality report

[Timer]
OnCalendar=*-*-* 06:00:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable -q --now sm1-quality.timer
systemctl enable -q sm1-collect.service
systemctl restart sm1-collect.service

echo "== disk"
df -h "$APP_DIR" | tail -1
free_gb=$(df --output=avail -BG "$APP_DIR" | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 30 ] || echo "WARNING: only ${free_gb} GB free; 100 traders need roughly 15-30 GB over 14 days"

sleep 5
systemctl --no-pager --lines=5 status sm1-collect.service || true
cat <<DONE

SM1 collector is running.
  live log:        journalctl -u sm1-collect -f
  stop / start:    systemctl stop sm1-collect   /   systemctl start sm1-collect
  quality report:  sudo -u $APP_USER bash -c 'cd $APP_DIR && $PY -m crypto_ai.smart_money quality'
  reports:         $APP_DIR/data_cache/smart_money/reports/
  update code:     re-run this script
DONE
