#!/usr/bin/env bash
# Daily backup: PostgreSQL dump + private/public media. Keeps 14 days in /opt/agency-backups.
set -euo pipefail
cd /opt/agency
DEST=/opt/agency-backups; mkdir -p "$DEST"; TS=$(date +%Y%m%d-%H%M)
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DEST/db-$TS.dump"
for v in media_private media_public; do
  docker run --rm -v agency_${v}:/v:ro -v "$DEST":/out alpine tar czf /out/${v}-$TS.tgz -C /v .
done
find "$DEST" -type f -mtime +14 -delete
echo "$(date) backup ok: $TS"
# Copy $DEST off the server (e.g. to S3) for real disaster recovery:
#   aws s3 sync /opt/agency-backups s3://YOUR-BUCKET/agency-backups
