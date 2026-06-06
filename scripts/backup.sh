#!/bin/bash
set -e
source /opt/snra/ministry/.env
BACKUP_DIR=/opt/snra/backups
mkdir -p $BACKUP_DIR
FNAME=$BACKUP_DIR/snra_ministry_$(date +%Y%m%d_%H%M%S).sql
mysqldump -u snra_user -p"$DB_PASSWORD" snra_ministry > $FNAME
gzip $FNAME
echo "Backup: $FNAME.gz"
find $BACKUP_DIR -name "*.sql.gz" -mtime +30 -delete
