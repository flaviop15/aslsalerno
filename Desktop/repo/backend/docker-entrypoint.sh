#!/bin/sh
# Avvio del container: migrazioni, worker di ingestion in background, API in foreground.
#
# Il worker è un processo a sé nella stessa immagine: se muore l'API resta in
# piedi, e viceversa. Va tenuto presente che nessuno lo riavvia da solo — se
# serve resilienza va promosso a servizio separato con la sua restart policy.
set -e

alembic upgrade head

if [ "${SORESA_SYNC_ENABLED:-0}" = "1" ]; then
    python -m src.ingestion.sync --loop &
    echo "ingestion: worker avviato (pid $!)"
else
    echo "ingestion: disattivata (SORESA_SYNC_ENABLED != 1)"
fi

exec uvicorn src.api:app --host 0.0.0.0 --port "${PORT:-8080}"
