"""AI-assist endpoints: notes → suggested field updates."""

import json
import math
import os
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.utils.session import require_api_login

router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(require_api_login)])

_LABEL_MAP = {
    "payed": "Ticket pagato",
    "contacted": "Paziente contattato",
    "no_show": "Rischio no-show",
    "alternativePhone": "Recapito alternativo per televisita",
    "alternativePhoneRef": "Referente recapito alternativo",
    "visitOutcomeAsl": "Esito visita ASL",
}

_EMPTY_PLACEHOLDERS = {"—", "(vuoto)", "-", ""}

# ---------- no-show adjustment ----------

def _logit(p: float) -> float:
    return math.log(p / (1 - p))

def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))

_CONTRIBUTI: dict[str, float] = {
    "pay_non_pagato":            0.8,
    "pay_pagato_senza_ricevuta": 0.4,
    "pay_da_verificare":         0.2,
    "trasporto":   0.9,
    "incertezza":  1.0,
    "salute":      0.5,
    "impegni":     0.5,
    "confusione":  0.6,
    "trasporto_ok": -0.9,
    "ferie":        -0.7,
    "motivazione":  -0.6,
    "conferma":     -0.3,
}

def _aggiusta_noshow(
    p_modello: float,
    payed: str,
    fattori_rischio: list[str],
    fattori_protettivi: list[str],
) -> float:
    z = _logit(min(max(p_modello, 1e-4), 1 - 1e-4))
    if payed in ("non_pagato", "pagato_senza_ricevuta", "da_verificare"):
        z += _CONTRIBUTI[f"pay_{payed}"]
    for f in fattori_rischio + fattori_protettivi:
        z += _CONTRIBUTI.get(f, 0.0)
    return _sigmoid(z)

_PAYED_DISPLAY = {
    "pagato": "Pagato",
    "non_pagato": "Non pagato",
    "pagato_senza_ricevuta": "Pagato senza ricevuta",
    "da_verificare": "Da verificare",
}


def _regex_suggest(notes: str, appointment: dict) -> list[dict]:
    """Regex fallback when LLM credentials are not available."""
    suggestions: list[dict] = []

    contacted_true = re.search(
        r'\b(?:ho\s+)?(?:chiamato|contattato|sentito|parlato\s+con|richiamato|ha\s+confermato|confermato|ha\s+risposto|mi\s+ha\s+richiamato|abbiamo\s+parlato)\b',
        notes, re.IGNORECASE,
    )
    contacted_false = re.search(
        r'\b(?:non\s+risponde|squilla\s+a\s+vuoto|irraggiungibile|non\s+contattabile|numero\s+errato|non\s+ha\s+risposto|ho\s+lasciato\s+un\s+messaggio|nessuna\s+risposta|linea\s+occupata)\b',
        notes, re.IGNORECASE,
    )
    current_contacted = bool(appointment.get("contacted"))
    if contacted_true and not contacted_false and not current_contacted:
        suggestions.append({"field": "contacted", "label": "Paziente contattato", "current": "No", "suggested": "true"})
    elif contacted_false and not contacted_true and current_contacted:
        suggestions.append({"field": "contacted", "label": "Paziente contattato", "current": "Sì", "suggested": "false"})

    current_no_show = appointment.get("no_show")
    no_show_low = re.search(
        r'\b(?:si\s+far[àa]\s+accompagnare|viene\s+con|verr[àa]\s+con|accompagnato\s+da|ha\s+chi\s+lo\s+porta|ha\s+organizzato|ha\s+prenotato\s+il\s+taxi|ha\s+preso\s+ferie|ha\s+confermato|sar[àa]\s+presente|ci\s+tiene\s+molto|confermato\s+la\s+presenza|conferma\s+(?:di\s+)?(?:essere\s+)?present|verr[àa]\s+senz[a-z]*|ci\s+sar[àa])\b',
        notes, re.IGNORECASE,
    )
    no_show_high = re.search(
        r'\b(?:non\s+ha\s+chi\s+lo\s+porta|forse\s+non\s+viene|potrebbe\s+disdire|ha\s+dubbi|non\s+[eè]\s+convinto|difficolt[àa]\s+a\s+spostarsi|non\s+si\s+ricordava)\b',
        notes, re.IGNORECASE,
    )
    if no_show_low and not no_show_high and current_no_show is not None:
        new_val = max(0, round(float(current_no_show) * 0.6))
        if new_val != round(float(current_no_show)):
            suggestions.append({"field": "no_show", "label": "Rischio no-show", "current": f"{float(current_no_show):.1f}%", "suggested": str(new_val)})
    elif no_show_high and not no_show_low and current_no_show is not None:
        new_val = min(100, round(float(current_no_show) * 1.4 + 10))
        if new_val != round(float(current_no_show)):
            suggestions.append({"field": "no_show", "label": "Rischio no-show", "current": f"{float(current_no_show):.1f}%", "suggested": str(new_val)})

    # Extract alternative phone number if mentioned
    alt_ref_match = re.search(
        r'\b(?:figlio|figlia|moglie|marito|sorella|fratello|madre|padre|nipote|coniuge|familiare|referente)\b',
        notes, re.IGNORECASE,
    )
    # Look for a phone number that is NOT the patient's own (appears near a reference word)
    phone_match = re.search(r'\b((?:\+39[\s\-]?)?0?\d[\d\s\-]{6,14}\d)\b', notes)
    if phone_match:
        candidate = re.sub(r'[\s\-]', '', phone_match.group(1))
        current_primary = re.sub(r'[\s\-]', '', str(appointment.get("patientPhone") or ""))
        current_alt = appointment.get("alternativePhone") or ""
        if len(candidate) >= 8 and candidate != current_primary and candidate != re.sub(r'[\s\-]', '', current_alt):
            suggestions.append({"field": "alternativePhone", "label": "Recapito alternativo per televisita", "current": current_alt or "—", "suggested": candidate})
            if alt_ref_match:
                ref_word = alt_ref_match.group(0).capitalize()
                current_ref = appointment.get("alternativePhoneRef") or ""
                if ref_word != current_ref:
                    suggestions.append({"field": "alternativePhoneRef", "label": "Riferente recapito alternativo", "current": current_ref or "—", "suggested": ref_word})

    return suggestions


def _llm_suggest(notes: str, appointment: dict) -> list[dict]:
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(
        base_url=os.environ["LLM_BASE_URL"],
        api_key=os.environ["LLM_API_KEY"],
        model=os.environ["LLM_MODEL"],
        temperature=0,
    )

    current_payed = appointment.get("payed") or ""
    current_contacted = bool(appointment.get("contacted"))
    current_no_show = appointment.get("no_show")
    current_no_show_str = f"{float(current_no_show):.1f}%" if current_no_show is not None else "(non impostato)"

    prompt = f"""Sei un assistente per operatori di una ASL. Leggi le note di una telefonata al paziente ed estrai SOLO le informazioni presenti in modo chiaro ed esplicito. Non dedurre nulla che non sia scritto e non calcolare probabilità: il rischio di no-show viene calcolato altrove a partire dai campi che estrai.

NOTE: "{notes}"

Estrai questi campi:

1) contacted (true | false | null)

   L'operatore ha parlato col paziente o con un familiare?

   true  → "ha risposto", "ho parlato con lui/lei", "ha confermato", "ho sentito la figlia/moglie"

   false → "non risponde", "squilla a vuoto", "irraggiungibile", "va in segreteria", "ho lasciato un messaggio"

   null  → le note non dicono nulla sul contatto

2) payed (pagato | non_pagato | pagato_senza_ricevuta | da_verificare | null)

   pagato                 → ha pagato e la ricevuta risulta ("ha pagato", "ticket saldato", "ha la ricevuta")

   non_pagato             → non ha ancora pagato ("non ha pagato", "deve ancora pagare", "pagherà allo sportello")

   pagato_senza_ricevuta  → dice di aver pagato ma non ha/non mostra la ricevuta ("pagato ma non trova la ricevuta")

   da_verificare          → situazione incerta ("non sa se deve pagare", "da verificare", "dubbio sul pagamento")

   null                   → le note non parlano di pagamento

   ATTENZIONE alla negazione: "non ha pagato" → non_pagato, mai pagato.

3) fattori_rischio_noshow (array, può essere vuoto [])

   OSTACOLI CONCRETI alla presenza. Usa esclusivamente queste etichette:

   - "trasporto"   → non ha chi lo accompagni, problemi di trasporto, "non ha la macchina"

   - "incertezza"  → "forse non viene", "ha dubbi", "non è convinto", "stava per disdire", "potrebbe disdire"

   - "salute"      → sta male, problema di salute che ostacola la presenza

   - "impegni"     → lavoro o altri impegni in conflitto con l'orario

   - "confusione"  → non ricorda l'appuntamento, confuso su data/ora/luogo

   Nessun ostacolo chiaro → [].

4) fattori_protettivi (array, può essere vuoto [])

   Segnali che il paziente è organizzato/motivato a presentarsi. Usa esclusivamente queste etichette:

   - "trasporto_ok"  → ha organizzato come arrivare (accompagnato, taxi, mezzi)

   - "ferie"         → ha preso ferie/permesso per l'appuntamento

   - "motivazione"   → ci tiene molto, "non vede l'ora"

   - "conferma"      → ha confermato esplicitamente che verrà

   Nessun segnale chiaro → [].

   REGOLA: se un ostacolo è stato RISOLTO (es. "non aveva la macchina ma lo accompagna il figlio"),
   metti SOLO il fattore protettivo ("trasporto_ok"), NON anche l'ostacolo ("trasporto").

5) note_rischio (stringa breve | null)

   Sintesi (max ~12 parole) dell'ostacolo, presa dalle note. null se fattori_rischio_noshow è vuoto.

6) alternativePhoneRef (stringa breve | null)

   Chi è il contatto alternativo per la televisita (es. "Figlia del paziente", "Moglie", "Figlio").

   Estrailo solo se le note indicano esplicitamente un recapito alternativo con una relazione.

   null → nessun contatto alternativo menzionato.

7) alternativePhone (stringa | null)

   Numero di telefono alternativo menzionato nelle note. Estrailo esattamente come scritto.

   null → nessun numero alternativo menzionato.

8) visitOutcomeAsl (stringa breve | null)

   Esito della visita ASL riportato nelle note (es. "Visita effettuata", "Paziente assente", "Rinviata al...").

   Estrailo solo se le note descrivono esplicitamente l'esito della visita già avvenuta.

   null → nessun esito di visita riportato.

REGOLE GENERALI:

- Includi un valore solo se chiaramente supportato dalle note; in caso di dubbio usa null (o [] per gli array).

- Non inventare e non incrociare i campi: non dedurre il pagamento dal fatto che il paziente verrà, né viceversa.

ESEMPI:

Note: "Risponde la moglie, lui è al lavoro. Dice che ha già pagato il ticket. Verrà di sicuro."

Output: {{"contacted": true, "payed": "pagato", "fattori_rischio_noshow": [], "fattori_protettivi": ["conferma"], "note_rischio": null, "alternativePhoneRef": null, "alternativePhone": null, "visitOutcomeAsl": null}}

Note: "Non risponde, squilla a vuoto. Lasciato messaggio in segreteria."

Output: {{"contacted": false, "payed": null, "fattori_rischio_noshow": [], "fattori_protettivi": [], "note_rischio": null, "alternativePhoneRef": null, "alternativePhone": null, "visitOutcomeAsl": null}}

Note: "Ho parlato con lui. Non ha ancora pagato. Non ha nessuno che lo accompagni e non sa se riesce a venire."

Output: {{"contacted": true, "payed": "non_pagato", "fattori_rischio_noshow": ["trasporto", "incertezza"], "fattori_protettivi": [], "note_rischio": "nessuno può accompagnarlo, non sa se viene", "alternativePhoneRef": null, "alternativePhone": null, "visitOutcomeAsl": null}}

Note: "Risponde la figlia. Non aveva la macchina ma lo accompagna lei. Ha preso il pomeriggio libero apposta. Per qualsiasi comunicazione chiamare la figlia al 3334455667."

Output: {{"contacted": true, "payed": null, "fattori_rischio_noshow": [], "fattori_protettivi": ["trasporto_ok", "ferie"], "note_rischio": null, "alternativePhoneRef": "Figlia del paziente", "alternativePhone": "3334455667", "visitOutcomeAsl": null}}

Rispondi SOLO con l'oggetto JSON, senza testo aggiuntivo né backtick."""

    response = llm.invoke([("human", prompt)])
    raw = response.content.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw).strip()

    extracted = json.loads(raw)

    suggestions = []

    # contacted
    contacted_val = extracted.get("contacted")
    if contacted_val is not None:
        new_contacted = "true" if contacted_val else "false"
        current_contacted_str = "true" if current_contacted else "false"
        if new_contacted != current_contacted_str:
            suggestions.append({
                "field": "contacted",
                "label": _LABEL_MAP["contacted"],
                "current": "Sì" if current_contacted else "No",
                "suggested": new_contacted,
            })

    # payed — extracted for no_show adjustment only, not suggested
    payed_val = extracted.get("payed") or ""

    # alternativePhone
    alt_phone_val = extracted.get("alternativePhone") or ""
    current_alt_phone = appointment.get("alternativePhone") or ""
    if alt_phone_val and alt_phone_val != current_alt_phone:
        suggestions.append({
            "field": "alternativePhone",
            "label": _LABEL_MAP["alternativePhone"],
            "current": current_alt_phone or "—",
            "suggested": alt_phone_val,
        })

    # alternativePhoneRef — only suggest when a phone is also present
    alt_phone_ref_val = extracted.get("alternativePhoneRef") or ""
    current_alt_phone_ref = appointment.get("alternativePhoneRef") or ""
    if alt_phone_ref_val and alt_phone_ref_val != current_alt_phone_ref and (alt_phone_val or current_alt_phone):
        suggestions.append({
            "field": "alternativePhoneRef",
            "label": _LABEL_MAP["alternativePhoneRef"],
            "current": current_alt_phone_ref or "—",
            "suggested": alt_phone_ref_val,
        })

    # visitOutcomeAsl
    visit_outcome_val = extracted.get("visitOutcomeAsl") or ""
    current_visit_outcome = appointment.get("visitOutcomeAsl") or ""
    if visit_outcome_val and visit_outcome_val != current_visit_outcome:
        suggestions.append({
            "field": "visitOutcomeAsl",
            "label": _LABEL_MAP["visitOutcomeAsl"],
            "current": current_visit_outcome or "—",
            "suggested": visit_outcome_val,
        })

    # no_show — adjusted mathematically from extracted factors
    if current_no_show is not None:
        fattori_rischio = extracted.get("fattori_rischio_noshow") or []
        fattori_protettivi = extracted.get("fattori_protettivi") or []
        p_new = _aggiusta_noshow(
            float(current_no_show) / 100,
            payed_val,
            fattori_rischio,
            fattori_protettivi,
        )
        new_val = round(p_new * 100)
        if new_val != round(float(current_no_show)):
            suggestions.append({
                "field": "no_show",
                "label": _LABEL_MAP["no_show"],
                "current": current_no_show_str,
                "suggested": str(new_val),
            })

    return suggestions


def _suggest_from_notes(notes: str, appointment: dict) -> list[dict]:
    required = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")
    if any(not os.environ.get(k) for k in required):
        return _regex_suggest(notes, appointment)
    try:
        return _llm_suggest(notes, appointment)
    except Exception:
        return _regex_suggest(notes, appointment)


class SuggestRequest(BaseModel):
    notes: str
    appointment: dict


@router.post("/suggest")
def suggest_fields(body: SuggestRequest) -> dict:
    """Return AI-generated field suggestions based on operator notes."""
    suggestions = _suggest_from_notes(body.notes.strip(), body.appointment)
    return {"suggestions": suggestions}
