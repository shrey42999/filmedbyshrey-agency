#!/usr/bin/env bash
# Runs ON the server (called by deploy.sh). Idempotent.
set -euo pipefail
APP=/opt/agency
cd "$APP"

need_sudo() { if [ "$(id -u)" -ne 0 ]; then sudo "$@"; else "$@"; fi; }

# 1) Docker + compose plugin
if ! command -v docker >/dev/null 2>&1; then
  echo "==> Installing Docker"
  if [ -f /etc/os-release ] && grep -qiE 'amazon|amzn' /etc/os-release; then
    need_sudo dnf install -y docker || need_sudo yum install -y docker
    need_sudo mkdir -p /usr/local/lib/docker/cli-plugins
    ARCH=$(uname -m); need_sudo curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${ARCH}" -o /usr/local/lib/docker/cli-plugins/docker-compose
    need_sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
  else
    curl -fsSL https://get.docker.com | need_sudo sh
  fi
  need_sudo systemctl enable --now docker
fi
need_sudo usermod -aG docker "$(whoami)" 2>/dev/null || true
DOCKER="need_sudo docker"

# 2) Swap on small instances (the frontend build needs ~1.5 GB)
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEM_MB" -lt 3500 ] && ! swapon --show | grep -q /swapfile; then
  echo "==> Adding 2 GB swap (RAM: ${MEM_MB} MB)"
  need_sudo fallocate -l 2G /swapfile || need_sudo dd if=/dev/zero of=/swapfile bs=1M count=2048
  need_sudo chmod 600 /swapfile && need_sudo mkswap /swapfile && need_sudo swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' | need_sudo tee -a /etc/fstab >/dev/null
fi

# 3) .env with generated secrets (first run only)
if [ ! -f .env ]; then
  echo "==> Creating .env with fresh secrets"
  cp .env.example .env
  SK=$(openssl rand -base64 48 | tr -d '\n/+=' | cut -c1-60)
  PW=$(openssl rand -base64 32 | tr -d '\n/+=' | cut -c1-32)
  sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${SK}|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${PW}|" .env
  chmod 600 .env
fi

# 4) Build and start
echo "==> Building and starting containers (first build takes several minutes)"
$DOCKER compose up -d --build --remove-orphans
$DOCKER image prune -f >/dev/null

# 5) Daily backups at 02:30 server time
need_sudo install -m 755 deploy/backup.sh /usr/local/bin/agency-backup
if ! need_sudo crontab -l 2>/dev/null | grep -q agency-backup; then
  (need_sudo crontab -l 2>/dev/null || true; echo "30 2 * * * /usr/local/bin/agency-backup >> /var/log/agency-backup.log 2>&1") | need_sudo crontab -
fi

# 6) Owner account (first run only)
if [ -n "${OWNER_EMAIL:-}" ] && [ ! -f .owner-created ]; then
  echo "==> Creating owner account"
  $DOCKER compose exec -T backend python manage.py create_owner "$OWNER_EMAIL" && touch .owner-created
fi

sleep 5
$DOCKER compose ps
code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/ || true)
echo "==> Home page HTTP status: $code"
