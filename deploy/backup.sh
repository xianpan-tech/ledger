#!/usr/bin/env bash
# 每天备份 SQLite，保留最近 30 份。cron: 0 3 * * * /opt/ledger/deploy/backup.sh
set -euo pipefail
source /etc/ledger.env
DIR=${BACKUP_DIR:-/var/backups/ledger}
mkdir -p "$DIR"
sqlite3 "$LEDGER_DB" ".backup '$DIR/ledger-$(date +%F).db'"
ls -1t "$DIR"/ledger-*.db | tail -n +31 | xargs -r rm --
