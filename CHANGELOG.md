# Changelog

Tutte le modifiche rilevanti al progetto sono annotate in questo file.

Il formato segue [Keep a Changelog](https://keepachangelog.com/it/1.1.0/); il
versionamento segue [Semantic Versioning](https://semver.org/lang/it/).

## [Non rilasciato]

**Il CUP diventa la sorgente delle prenotazioni.** Le televisite non si caricano
più a mano da Excel: un processo di allineamento interroga le API SORESA e
aggiorna il database da solo.

### Aggiunto

- **Ingestion da API SORESA** (`src/ingestion/`). Un processo separato che, per
  ogni giorno della finestra configurata, recupera le prenotazioni in
  telemedicina, risolve l'anagrafica di ogni assistito e scrive tramite
  `save_appointments`. Comprende rinnovo automatico del token OAuth, riprova
  sugli errori di rete e cache delle anagrafiche per codice fiscale.
  Eseguibile anche a mano su un intervallo di date:
  `python -m src.ingestion.sync --from 2026-07-30 --to 2026-08-03`.
- **Avvio del worker insieme all'applicativo**: `docker-entrypoint.sh` lo stacca
  in background e lascia l'API in foreground, nella stessa immagine. Parte solo
  se `SORESA_SYNC_ENABLED=1`.
- **Colonna `indirizzoResidenza`** nella tabella `appointments`, con migrazione
  `003_add_indirizzo_residenza`. Contiene indirizzo e comune di residenza, cioè
  quello che prima finiva in `postazione`.
- **Strumenti di verifica** nella root del repo: `fetch_orders.py`,
  `fetch_patient.py` e `fetch_patients_batch.py` per scaricare le risposte
  grezze, `orders_to_csv.py` per confrontare i campi dell'API con le colonne del
  database e produrre il report di copertura.
- **Test e strumenti di qualità**: prima suite del progetto (21 test su mapping
  e orchestrazione, senza rete né database), con pytest, ruff e mypy `strict`
  configurati in `pyproject.toml`. Il controllo di mypy è per ora limitato a
  `src/ingestion`: il resto del backend non è annotato.
- **`.gitignore`**: esclude credenziali (`.env`, environment Postman, curl) e
  dati sanitari reali (risposte dell'API, anagrafiche scaricate, CSV derivati),
  che finora erano solo non tracciati e sarebbero finiti nel repository al primo
  `git add -A`.
- `comuneResidenza`, `indirizzoResidenza` e `attendingDoctor` sono ora descritti
  alla ricerca in linguaggio naturale, che quindi può interrogarli.

### Modificato

- **`postazione` non viene più popolata in creazione.** Torna a essere un campo
  del solo operatore; l'indirizzo che vi veniva scritto ha ora una colonna
  propria.
- L'errore mostrato quando la tabella non esiste non invita più a caricare un
  file, che non è più possibile.

### Rimosso

- **Caricamento delle prenotazioni da file Excel**: endpoint `POST /upload`,
  pagina `/upload`, template, script, foglio di stile e voce di menu. Con l'API
  come sorgente unica non esiste più un percorso manuale di caricamento: se
  SORESA è irraggiungibile, le prenotazioni non entrano finché non torna.
  La sezione televisita della dashboard, che legge un Excel di saturazione
  direttamente nel browser, non è interessata.
- Residui del percorso Excel: la cartella `data/` con generatore e template di
  esempio, le costanti `DATA_DIR`/`APPOINTMENTS_XLSX` e la dipendenza
  `openpyxl`, che nessuno importava più.

### Note tecniche

- **Fuso orario.** I timestamp SORESA hanno il suffisso `Z` e sono GMT (da
  specifica). Il mapping li converte a `Europe/Rome`: senza conversione tutti
  gli orari a video sarebbero sbagliati di un'ora in inverno e due in estate.
- **Recapito telefonico.** Cascata `patientPhoneNumber1` → `patientPhoneNumber2`
  → `booking.phoneNumber`; i segnaposto del CUP (sequenze di zeri) vengono
  scartati. I recapiti dell'anagrafica non entrano nella cascata: sono per lo
  più segnaposto e, dove validi, coincidono con quelli della prenotazione.
- **Medico curante.** Arriva da `generalPractitioner` dell'anagrafica, non da
  `requestUser` della prenotazione: quest'ultimo è l'account che ha digitato la
  prenotazione a sportello, non il medico dell'assistito.
- **La migrazione 003 non svuota `postazione`** sulle righe già a database: su
  una riga toccata da un operatore il valore inserito a mano non è
  distinguibile da quello seminato dall'import, e cancellarlo perderebbe un
  dato. Sulle righe esistenti il valore resta quindi in entrambe le colonne.
- **Nessuno riavvia il worker di ingestion.** È un processo figlio
  dell'entrypoint: se muore, l'API resta in piedi e l'allineamento si ferma in
  silenzio fino al riavvio del container. Se serve resilienza va promosso a
  servizio separato con la sua restart policy.
- **`SORESA_APIKEY` non è nota.** In produzione il gateway Kong potrebbe
  richiedere quell'header; il client lo invia se configurato, ma non è mai
  stato provato con una chiave.

### Procedura di rilascio

- **Svuotare la tabella `appointments` prima del primo allineamento.** La chiave
  primaria è `(id, scheduledDate)` e le righe caricate da Excel usano come `id`
  la colonna `APPUNTAMENTO`, che non è detto coincida con l'`id` dell'ordine
  SORESA: se non coincide, ogni appuntamento già presente si sdoppia invece di
  aggiornarsi. Partire da tabella vuota elimina il problema alla radice.
  Attenzione: **si perde anche il lavoro degli operatori** su quelle righe
  (contatti, note, esiti, postazioni) e le voci di `audit_log` restano orfane.
- **Lo storico non torna da solo.** Il worker allinea da oggi in avanti; per
  recuperare le giornate passate serve una passata manuale sull'intervallo
  voluto, e con un `--status-mask` che comprenda erogato e non erogato
  (`9` = prenotato + erogato, `25` = anche non erogato).

### Da decidere prima del rilascio

- `prescriptionAmount`: l'import Excel vi scrive l'NRE, ma il campo è
  documentato ovunque come importo del ticket in euro.
- `patientEmail`: l'unica email disponibile è quella di chi ha prenotato, che
  spesso è un familiare. L'anagrafica non ne espone mai una.
- `executionUnit`: mostrare l'unità erogante o l'agenda, che è più specifica.

## [0.1.0] — 2026-07-21

Prima versione dell'applicativo di gestione delle televisite.

### Aggiunto

- Backend FastAPI con autenticazione, MFA via TOTP e gestione utenti con ruoli
  (`admin`, `operatore`).
- Caricamento delle prenotazioni da file Excel nel formato della worklist ASL.
- Persistenza su PostgreSQL: tabelle `appointments`, `users` e `audit_log`
  (migrazioni `001_initial_schema` e `002_add_user_role`).
- Dashboard operativa con filtri, dettaglio della prenotazione, registrazione di
  contatto ed esito, e log delle modifiche.
- Ricerca in linguaggio naturale tradotta in SQL.
- Stima del rischio di mancata presentazione (`no_show`).

[Non rilasciato]: https://github.com/flaviop15/aslsalerno/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/flaviop15/aslsalerno/releases/tag/v0.1.0
