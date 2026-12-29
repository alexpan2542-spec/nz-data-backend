#!/usr/bin/env bash
# Daily backup of the nzgeo database on the Droplet (cron: /etc/cron.d/nz-data-backup).
# Writes /opt/nz-data/backups/nzgeo-YYYY-MM-DD.dump (pg_dump custom format) and
# deletes dumps older than 7 days.
#
# Restore: docker compose exec -T db pg_restore -U nzgeo -d nzgeo --clean --if-exists \
#              --no-owner < backups/nzgeo-YYYY-MM-DD.dump
#
# The backups stay on the same server: they help after a bad migration or a
# mistake, not if the Droplet is lost. Later: copy them off the server (S3).
set -euo pipefail

cd /opt/nz-data
out="backups/nzgeo-$(date +%F).dump"
tmp="$out.part"

docker compose exec -T db pg_dump -Fc -U nzgeo -d nzgeo > "$tmp"
mv "$tmp" "$out"
chmod 600 "$out"
find backups -name 'nzgeo-*.dump' -mtime +7 -delete

echo "$(date -Is) backup ok: $out ($(du -h "$out" | cut -f1))"
