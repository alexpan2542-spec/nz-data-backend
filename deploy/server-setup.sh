#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 Droplet (after "Rebuild"). Run as root:
#   ssh root@<droplet> 'bash -s' < deploy/server-setup.sh
# Safe to run again: every step checks first.
#
#   1. security updates, and automatic ones from now on
#   2. 2 GB swap (the Droplet has 1 GB RAM)
#   3. firewall: only SSH, HTTP, HTTPS
#   4. SSH: keys only, no passwords
#   5. Docker + Docker Compose (Ubuntu's own packages)
#   6. the app folder /opt/nz-data and a daily database backup
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

echo "== 1. updates"
apt-get update -q
apt-get upgrade -y -q
apt-get install -y -q unattended-upgrades ufw rsync
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== 2. swap"
if ! swapon --show | grep -q /swapfile; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
# Use swap only when RAM is really full (default 60 swaps too early for a database)
echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf
sysctl -q --system

echo "== 3. firewall"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment 'SSH'
ufw allow 80/tcp comment 'HTTP (Caddy)'
ufw allow 443/tcp comment 'HTTPS (Caddy)'
ufw allow 443/udp comment 'HTTP/3 (Caddy)'
ufw --force enable

echo "== 4. SSH: keys only"
# sshd uses the FIRST value it reads, and files in sshd_config.d are read in
# name order: 00- comes before the cloud image's 50-cloud-init.conf
cat > /etc/ssh/sshd_config.d/00-keys-only.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
CONF
sshd -t
systemctl reload ssh

echo "== 5. Docker"
apt-get install -y -q docker.io docker-compose-v2
systemctl enable --now docker

echo "== 6. app folder and backups"
mkdir -p /opt/nz-data/backups
chmod 700 /opt/nz-data/backups
cat > /etc/cron.d/nz-data-backup <<'CRON'
# Daily database backup at 03:30 (server time, UTC), keeps the last 7 days
30 3 * * * root /opt/nz-data/deploy/backup.sh >> /var/log/nz-data-backup.log 2>&1
CRON

echo "== done"
free -h | sed -n '1,3p'
ufw status | head -8
docker --version
docker compose version
