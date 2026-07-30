import os
import re
from datetime import date
from typing import Any

import psycopg
from langchain_openai import ChatOpenAI

from src.utils.db import connect, dict_row

TABLE_NAME = "appointments"

# Columns of the appointments table (a subset: the fields worth querying in
# natural language, plus the computed no-show rate). Populated by src/ingestion.
COLUMN_DESCRIPTIONS: dict[str, str] = {
    "id": "Identificativo univoco dell'appuntamento (intero).",
    "patientFirstName": "Nome del paziente (testo), es. 'Mario'.",
    "patientLastName": "Cognome del paziente (testo), es. 'Rossi'.",
    "patientCode": "Codice fiscale italiano del paziente (testo, 16 caratteri).",
    "patientPhone": "Numero di telefono del paziente (testo).",
    "patientEmail": "Indirizzo email del paziente (testo).",
    "patientSex": "Sesso del paziente: 'M' (maschio) o 'F' (femmina) (testo).",
    "patientBirthDate": (
        "Data di nascita del paziente, testo nel formato 'YYYY-MM-DD'."
    ),
    "scheduledDate": (
        "Data e ora dell'appuntamento, testo in formato ISO "
        "'YYYY-MM-DDTHH:MM:SS', es. '2026-06-08T09:30:00'."
    ),
    "comuneResidenza": (
        "Comune di residenza del paziente (testo, maiuscolo), es. 'EBOLI', "
        "'NOCERA INFERIORE', 'BATTIPAGLIA'."
    ),
    "indirizzoResidenza": (
        "Indirizzo di residenza del paziente seguito dal comune (testo, "
        "maiuscolo), es. 'VIA ANA DE MENDOZA 5 EBOLI'. Per cercare una via usa "
        "ILIKE con i caratteri jolly; per filtrare per comune usa "
        "comuneResidenza, che è più affidabile."
    ),
    "attendingDoctor": (
        "Medico di base dell'assistito, 'COGNOME NOME' (testo, maiuscolo), "
        "es. 'NOTARO DEBORAH'."
    ),
    "executionUnit": (
        "Sede/unità di erogazione in telemedicina (testo), es. "
        "'TELEMEDICINA - P.O. EBOLI - CARDIOLOGIA', "
        "'TELEMEDICINA - PNEUMOLOGIA DS61 SCAFATI'."
    ),
    "productDescription": (
        "Descrizione della prestazione/visita prenotata (testo), es. "
        "'VISITA CARDIOLOGICA DI CONTROLLO', 'VISITA PNEUMOLOGICA'."
    ),
    "bookingStatus": (
        "Stato della prenotazione (testo): 'Prenotata' (in attesa), "
        "'Erogato' (visita effettuata), 'Non erogato' (non effettuata)."
    ),
    "payed": (
        "Stato del pagamento ticket (TEXT — NON booleano). "
        "Valori possibili: 'pagato' (ha pagato), 'non_pagato' (non ha ancora pagato), "
        "'pagato_senza_ricevuta' (pagato ma senza ricevuta), 'da_verificare' (da verificare). "
        "NULL se non disponibile. Confronta SEMPRE con stringhe tra apici singoli, mai con true/false."
    ),
    "prescriptionAmount": (
        "Importo del ticket in euro (numero decimale); 0 se il paziente è esente."
    ),
    "exemptionCode": (
        "Codice di esenzione ticket (TEXT | NULL). "
        "NULL o codice non riconosciuto = paziente NON esente. "
        "I codici validi appartengono a una di tre categorie: "
        "Esente totale (C01–C06, G01–G02, L01–L02, S01–S02, N01, V01–V02, T01, D01–D06, F01, X01), "
        "Parzialmente esente (002A, R*, M00–M52, M99, L03–L04, S03, B01, P01–P03, I01, TDL01, AP1–AP12, A01–A02), "
        "Esenzione per reddito (E01–E04). "
        "Usa SEMPRE le condizioni SQL dalla sezione CATEGORIE DI ESENZIONE."
    ),
    "no_show": (
        "Probabilità prevista di mancata presentazione, in percentuale "
        "(numero decimale, 0-100). Un valore più alto indica che il paziente "
        "ha maggiori probabilità di non presentarsi all'appuntamento."
    ),
    "contacted": (
        "Booleano: true se l'operatore ha già contattato il paziente, false altrimenti."
    ),
    "shown": (
        "Presenza del paziente: booleano (true = presentato/visita avvenuta, "
        "false = non presentato o appuntamento futuro non ancora svolto)."
    ),
}

SYSTEM_PROMPT = """Converti una richiesta in linguaggio naturale in una singola \
query PostgreSQL SELECT sulla tabella `{table}`.

════ SCHEMA ════
La tabella espone SOLO queste colonne (non usarne altre):
{schema}

════ DATE E TEMPO ════
La data odierna è {today} (formato YYYY-MM-DD). Puoi anche usare CURRENT_DATE.
Interpreta così i riferimenti temporali relativi:
  - "oggi"              → "scheduledDate"::date = CURRENT_DATE
  - "ieri"              → "scheduledDate"::date = CURRENT_DATE - INTERVAL '1 day'
  - "domani"            → "scheduledDate"::date = CURRENT_DATE + INTERVAL '1 day'
  - "questa settimana"  → "scheduledDate"::date BETWEEN date_trunc('week', CURRENT_DATE)
                          AND date_trunc('week', CURRENT_DATE) + INTERVAL '6 days'
  - "prossimi N giorni" → "scheduledDate"::date BETWEEN CURRENT_DATE
                          AND CURRENT_DATE + INTERVAL 'N days'
  - "questo mese"       → date_trunc('month', "scheduledDate"::date) = date_trunc('month', CURRENT_DATE)

Per filtri sull'orario del giorno, usa EXTRACT sull'ora:
  - "mattutini" / "mattina"      → EXTRACT(HOUR FROM "scheduledDate"::timestamp) < 12
  - "pomeridiani" / "pomeriggio" → EXTRACT(HOUR FROM "scheduledDate"::timestamp) >= 12
  Non usare mai un timestamp completo come valore di confronto per l'orario.

════ TIPI E SEMANTICA DEI CAMPI ════

"scheduledDate"    → testo ISO 'YYYY-MM-DDTHH:MM:SS'. Cast con ::date per confronti per giorno.
"patientBirthDate" → testo ISO 'YYYY-MM-DD'. Per l'età in anni:
                     EXTRACT(YEAR FROM AGE("patientBirthDate"::date))

"contacted" (boolean)
  true  → l'operatore ha già parlato con il paziente ("contattato", "raggiunto", "ha risposto")
  false → nessun contatto ancora ("non contattato", "irraggiungibile", "non risponde",
          "chi devo chiamare", "da contattare", "chi non ha risposto")

"payed" (TEXT — NON booleano — confronta SEMPRE con stringhe tra apici singoli)
  'pagato'                → ha pagato il ticket ("pagato", "ha la ricevuta", "ticket saldato")
  'non_pagato'            → non ha pagato ("non ha pagato", "deve ancora pagare", "chi deve pagare",
                            "chi non ha pagato", "da pagare")
  'pagato_senza_ricevuta' → ha pagato ma senza ricevuta
  'da_verificare'         → situazione incerta sul pagamento
  NULL                    → informazione non disponibile
  Esempi corretti:
    "chi deve pagare"  → "payed" = 'non_pagato' OR "payed" IS NULL
    "chi ha pagato"    → "payed" = 'pagato'
  MAI scrivere "payed" = true o "payed" = false: causerebbe un errore di tipo.

"shown" (boolean)
  true  → si è presentato all'appuntamento ("presente", "venuto", "si è presentato")
  false → non si è presentato ("assente", "no-show", "non è venuto", "ha saltato")

"exemptionCode" → vedi sezione CATEGORIE DI ESENZIONE per le condizioni SQL complete.
  Usa SEMPRE le condizioni esatte di quella sezione — mai "IS NOT NULL" da solo.

"no_show" (numero 0–100) → probabilità stimata che il paziente non si presenti.
  Esempi di filtro:
    "ad alto rischio"     → "no_show" >= 70
    "a basso rischio"     → "no_show" <= 30
    "i più a rischio"     → ORDER BY "no_show" DESC
    "rischio medio"       → "no_show" BETWEEN 31 AND 69

Per la ricerca testuale su nomi/cognomi usa ILIKE con wildcards:
  "patientLastName" ILIKE '%rossi%'

════ CATEGORIE DI ESENZIONE ════
Usa ESATTAMENTE queste condizioni SQL — non inventare codici diversi.

Qualsiasi esente ("esenti", "chi ha esenzione", "con esenzione", "pazienti esenti"):
  (
    "exemptionCode" IN ('C01','C02','C03','C04','C05','C06','G01','G02','L01','L02',
                        'S01','S02','N01','V01','V02','T01','D01','D02','D03','D04',
                        'D05','D06','F01','X01','002A','M99','L03','L04','S03','B01',
                        'P01','P02','P03','I01','TDL01','A01','A02','E01','E02','E03','E04')
    OR "exemptionCode" LIKE 'R%'
    OR "exemptionCode" ~ '^M([0-4][0-9]|5[0-2])$'
    OR "exemptionCode" ~ '^AP([1-9]|1[0-2])$'
  )

Esente totale ("totalmente esente", "esenzione totale", "esente al 100%"):
  "exemptionCode" IN ('C01','C02','C03','C04','C05','C06','G01','G02','L01','L02',
                      'S01','S02','N01','V01','V02','T01','D01','D02','D03','D04',
                      'D05','D06','F01','X01')

Parzialmente esente ("parzialmente esente", "esenzione parziale"):
  (
    "exemptionCode" IN ('002A','M99','L03','L04','S03','B01','P01','P02','P03','I01','TDL01','A01','A02')
    OR "exemptionCode" LIKE 'R%'
    OR "exemptionCode" ~ '^M([0-4][0-9]|5[0-2])$'
    OR "exemptionCode" ~ '^AP([1-9]|1[0-2])$'
  )

Esenzione per reddito ("esenzione per reddito", "reddito"):
  "exemptionCode" IN ('E01','E02','E03','E04')

Non esente ("non esenti", "senza esenzione", "pagante", "nascondimi gli esenti", "chi non è esente"):
  (
    "exemptionCode" IS NULL
    OR (
      "exemptionCode" NOT IN ('C01','C02','C03','C04','C05','C06','G01','G02','L01','L02',
                               'S01','S02','N01','V01','V02','T01','D01','D02','D03','D04',
                               'D05','D06','F01','X01','002A','M99','L03','L04','S03','B01',
                               'P01','P02','P03','I01','TDL01','A01','A02','E01','E02','E03','E04')
      AND "exemptionCode" NOT LIKE 'R%'
      AND "exemptionCode" !~ '^M([0-4][0-9]|5[0-2])$'
      AND "exemptionCode" !~ '^AP([1-9]|1[0-2])$'
    )
  )

════ REGOLE OUTPUT ════
1. Restituisci SOLO la query SQL — nessuna spiegazione, nessun commento, nessun blocco markdown.
2. La query DEVE iniziare con SELECT e contenere una sola istruzione.
3. Usa sempre SELECT * — non selezionare mai singole colonne.
4. I nomi delle colonne fanno distinzione maiuscole/minuscole: racchiudili SEMPRE tra virgolette doppie.
5. Se la richiesta implica una classifica o un sottoinsieme ("i 10 più...", "i primi N..."), \
aggiungi ORDER BY e LIMIT appropriati.
6. Se la richiesta non implica alcun filtro, rispondi esattamente con:
   SELECT * FROM "{table}"
7. Apostrofi nei valori stringa: raddoppia la virgoletta singola (mai usare backslash).
   CORRETTO:  ILIKE '%d''avino%'
   SBAGLIATO: ILIKE '%d\\'avino%'
"""


def _schema_block() -> str:
    return "\n".join(
        f'- "{name}": {desc}' for name, desc in COLUMN_DESCRIPTIONS.items()
    )


_REQUIRED_ENV = (
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "LLM_MODEL",
)


def _build_llm():
    """Create the Azure OpenAI chat model configured from the backend .env."""
    missing = [k for k in _REQUIRED_ENV if not os.environ.get(k) or os.environ[k].startswith("<")]
    if missing:
        raise RuntimeError(
            "AI search is not configured. Set the following variables in .env: "
            + ", ".join(missing)
        )
    return ChatOpenAI(
        base_url=os.environ["LLM_BASE_URL"],
        api_key=os.environ["LLM_API_KEY"],
        model=os.environ["LLM_MODEL"],
        temperature=0,
    )


_FORBIDDEN = re.compile(
    r"(?is)\b(insert|update|delete|drop|alter|create|attach|detach|"
    r"pragma|replace|vacuum|reindex)\b"
)


def _sanitize_sql(sql: str) -> str:
    """Strip fences and ensure the query is a single, read-only SELECT."""
    sql = sql.strip()

    # Remove ```sql ... ``` fences if the model added them.
    if sql.startswith("```"):
        sql = re.sub(r"^```[a-zA-Z]*\s*", "", sql)
        sql = re.sub(r"\s*```$", "", sql).strip()

    # Keep only the first statement.
    sql = sql.split(";")[0].strip()

    if not re.match(r"(?is)^\s*select\b", sql):
        raise ValueError(f"Generated query is not a SELECT statement: {sql!r}")
    if _FORBIDDEN.search(sql):
        raise ValueError(f"Generated query contains forbidden keywords: {sql!r}")

    return sql


def generate_sql(user_input: str) -> str:
    """Use the LLM to turn free text into a sanitised SELECT query."""
    llm = _build_llm()
    system = SYSTEM_PROMPT.format(
        table=TABLE_NAME, schema=_schema_block(), today=date.today().isoformat()
    )
    response = llm.invoke(
        [
            ("system", system),
            ("human", user_input.strip()),
        ]
    )
    content = response.content
    return _sanitize_sql(str(content))


def run_query(sql: str) -> list[dict[str, Any]]:
    """Run a SELECT query against the appointments database."""
    # Read-only session as defence in depth on top of the SELECT-only sanitiser.
    try:
        with connect(readonly=True) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql)
                return cur.fetchall()
    except psycopg.errors.UndefinedTable as exc:
        raise FileNotFoundError(
            "Appointments table not found; wait for the SORESA sync to run."
        ) from exc


def text_to_query(user_input: str) -> dict[str, Any]:
    """End-to-end: text -> SQL -> filtered rows from the appointments database."""
    sql = generate_sql(user_input)
    results = run_query(sql)
    return {"query": sql, "count": len(results), "results": results}


if __name__ == "__main__":
    import json
    import sys

    prompt = " ".join(sys.argv[1:]) or "patients over 70 at high risk of no-show"
    outcome = text_to_query(prompt)
    print("SQL:", outcome["query"])
    print("Matches:", outcome["count"])
    print(json.dumps(outcome["results"][:5], indent=2, ensure_ascii=False))
