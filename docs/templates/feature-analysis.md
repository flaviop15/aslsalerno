# Analisi requisito — <nome>

> Da compilare prima di scrivere codice, per ogni feature o fix non banale.

## Descrizione funzionale

<Cosa deve fare, dal punto di vista di chi lo userà.>

## Criteri di accettazione

- **Dato** <contesto> **quando** <azione> **allora** <risultato atteso>
- ...

## Analisi di impatto

| Ambito | Impatto |
|---|---|
| Moduli toccati | |
| Database (colonne, migrazioni) | |
| API / endpoint | |
| Configurazione, variabili d'ambiente | |
| Prestazioni | |
| Sicurezza e dati personali | |
| Dipendenze | |
| Infrastruttura / deploy | |

## Dati personali

- Il requisito tratta dati sanitari o identificativi? Quali?
- Dove finiscono (database, log, file, servizi esterni)?

## Dubbi

| Dubbio | Bloccante | Risposta |
|---|---|---|
| | sì/no | |

> **Gate:** non si procede finché i dubbi bloccanti non hanno risposta.

## Complessità stimata

`bassa` / `media` / `alta` — se alta, serve un ADR.
