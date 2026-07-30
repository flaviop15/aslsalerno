# ASL Salerno — Gestione Televisite

Applicativo per la gestione delle prenotazioni in telemedicina dell'ASL di
Salerno. Le prenotazioni arrivano dal CUP Campania (SORESA); gli operatori le
lavorano da una dashboard: contattano il paziente, registrano l'esito.

## Struttura

Il progetto Python **non sta nella radice** del repository:

```
Desktop/repo/backend/     applicativo (FastAPI + PostgreSQL) — qui vive pyproject.toml
  src/ingestion/          recupero dati da SORESA: client, mapping, allineamento
  src/routes/             endpoint HTTP
  src/utils/database.py   schema e persistenza della tabella appointments
  alembic/versions/       migrazioni
  tests/
*.py (radice)             strumenti di verifica manuale sulle risposte dell'API
CHANGELOG.md              da aggiornare nello stesso commit della modifica
```

I comandi si lanciano dalla radice con il `Makefile`, che entra da sé nel
backend: `make install`, `make check`, `make test`.

## Come arrivano i dati

Due chiamate SORESA per prenotazione, unite sul codice fiscale:

- `GET /api/v3/system-apis/orders` — la prenotazione. Un giorno per chiamata.
- `GET /api/v3/system-apis/patients` — l'anagrafica: residenza e medico di base.

Il mapping verso le colonne del database sta in `src/ingestion/mapping.py` ed è
l'**unica** definizione: la usano sia l'allineamento sia `orders_to_csv.py`.
Aggiungendo una colonna al database va aggiornato anche lì.

L'allineamento gira come processo separato nella stessa immagine, staccato da
`docker-entrypoint.sh`, e parte solo con `SORESA_SYNC_ENABLED=1`.

## Cose che è facile sbagliare

- **I timestamp SORESA sono GMT** anche quando descrivono orari italiani. Vanno
  convertiti a `Europe/Rome` o gli operatori vedono l'orario sbagliato di 1-2h.
- **`requestUser` non è il medico curante**: è l'account che ha digitato la
  prenotazione allo sportello. Il medico di base sta in `generalPractitioner`
  dell'anagrafica.
- **`booking.email` è l'email di chi ha prenotato**, spesso un familiare, non
  del paziente. L'anagrafica non ne espone una.
- **I telefoni contengono segnaposto** (sequenze di zeri) da scartare.
- **La chiave della tabella è `(id, scheduledDate)`**: se l'identificativo
  cambia forma, le righe si duplicano invece di aggiornarsi.
- **I campi dell'operatore non vanno mai sovrascritti** da un allineamento: sono
  elencati in `EDITABLE_COLUMNS`.

## Dati e credenziali

Le risposte dell'API contengono **dati sanitari di persone reali** — nome,
codice fiscale, telefono, indirizzo, diagnosi. I file scaricati in locale
(`patients/`, `orders_prod_*.json`, i CSV) sono esclusi dal `.gitignore` e non
vanno committati, condivisi né incollati altrove.

Le credenziali SORESA di produzione stanno in `backend/.env` e nei file
`postman/`, anch'essi esclusi. Non vanno mai messe nel codice.

Prima di scrivere sul database di produzione: verificare cosa c'è già dentro.
