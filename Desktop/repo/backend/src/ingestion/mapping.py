"""Mapping tra le risposte SORESA e lo schema DB ``appointments``.

Le sorgenti sono due, una per prenotazione:

    GET /api/v3/system-apis/orders     -> la prenotazione (chi, quando, cosa)
    GET /api/v3/system-apis/patients   -> l'anagrafica (residenza, medico di base)

Modulo puro: non tocca database né rete, così resta verificabile sui JSON
scaricati a mano. È la sola definizione del mapping — la usa ``sync.py`` per
scrivere a database e lo script ``orders_to_csv.py`` per i CSV di controllo.

Riferimenti:
    - risposta orders: "150207_Specifiche Tecniche Telemedicina ASL SALERNO.pdf"
    - schema DB:       Desktop/repo/backend/src/utils/database.py (dict ``SCHEMA``)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

# Le date con suffisso 'Z' sono GMT (spec, "Indicazioni e prerequisiti"):
# vanno riportate all'ora locale prima di essere mostrate agli operatori.
SOURCE_TZ = ZoneInfo("UTC")
LOCAL_TZ = ZoneInfo("Europe/Rome")


class Coverage(Enum):
    """Quanto un campo del DB è coperto dalla risposta ``orders``."""

    DIRECT = "diretto"      # presente nel payload, copia 1:1
    DERIVED = "derivato"    # presente ma richiede trasformazione
    COMPUTED = "calcolato"  # prodotto dall'applicativo da dati sorgente
    INTERNAL = "operativo"  # compilato dagli operatori, la sorgente non c'entra
    MISSING = "assente"     # il dato non esiste nella risposta orders


@dataclass(frozen=True)
class FieldMap:
    """Regola di mapping di una singola colonna del DB.

    ``extract`` riceve sempre entrambe le sorgenti: il record ``orders`` e
    l'anagrafica ``patients`` (dizionario vuoto se non disponibile). I path in
    ``sources`` sono prefissati con ``patients:`` quando vengono dall'anagrafica.
    """

    column: str
    coverage: Coverage
    sources: tuple[str, ...] = ()
    extract: Callable[[dict[str, Any], dict[str, Any]], Any] | None = None
    note: str = ""
    verify: bool = False  # scelta da confermare prima di andare in produzione


# ---------- helper di lettura ----------

def dig(record: dict[str, Any], path: str) -> Any:
    """Legge un path puntato ('booking.diary.name'), None se un livello manca."""
    current: Any = record
    for key in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(key)
        if current is None:
            return None
    return current


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _phone(value: Any) -> str | None:
    """Scarta i segnaposto del CUP ('0000000000', '00000000000000')."""
    text = str(value or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) < 6 or len(set(digits)) == 1:
        return None
    return text


def to_local(value: Any) -> datetime | None:
    """Converte un timestamp GMT della risposta in datetime locale (Europe/Rome)."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        # Da Python 3.11 fromisoformat riconosce da sé il suffisso 'Z'.
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=SOURCE_TZ)
    return moment.astimezone(LOCAL_TZ)


def birth_date(record: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(record.get("patientBirthDate") or "").strip())
    except ValueError:
        return None


def age_at_appointment(record: dict[str, Any]) -> int | None:
    """Età del paziente il giorno dell'appuntamento (input di ``compute_no_show``)."""
    birth = birth_date(record)
    scheduled = to_local(record.get("scheduledDateTime"))
    if birth is None or scheduled is None:
        return None
    reference = scheduled.date()
    had_birthday = (reference.month, reference.day) >= (birth.month, birth.day)
    return reference.year - birth.year - (0 if had_birthday else 1)


# ---------- estrattori ----------
# Firma comune: (order, patient). ``patient`` è {} quando l'anagrafica manca.

def _order_id(order: dict[str, Any], patient: dict[str, Any]) -> int | None:
    try:
        return int(str(order.get("id")).strip())
    except (TypeError, ValueError):
        return None


def _scheduled_date(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    moment = to_local(order.get("scheduledDateTime"))
    return moment.strftime("%Y-%m-%dT%H:%M:%S") if moment else None


def _phone_pool(order: dict[str, Any]) -> list[str]:
    """Recapiti della prenotazione in ordine di preferenza, senza duplicati.

    Cascata concordata: patientPhoneNumber1, poi patientPhoneNumber2, poi il
    numero indicato in fase di prenotazione. L'anagrafica non entra: i suoi
    ``contacts.phoneNumbers`` sono per lo più segnaposto e, dove sono validi,
    coincidono con questi.
    """
    pool: list[str] = []
    for candidate in (
        order.get("patientPhoneNumber1"),
        order.get("patientPhoneNumber2"),
        dig(order, "booking.phoneNumber"),
    ):
        number = _phone(candidate)
        if number and number not in pool:
            pool.append(number)
    return pool


def _patient_phone(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    pool = _phone_pool(order)
    return pool[0] if pool else None


def _other_phone(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    """Recapito successivo della cascata, così non si perde nulla."""
    pool = _phone_pool(order)
    return pool[1] if len(pool) > 1 else None


def _payed(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    value = order.get("payed")
    if value is None:
        return None
    return "pagato" if value else "non_pagato"


def _amount(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    value = order.get("prescriptionAmount")
    if value is None:
        return None
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return _text(value)


def _general_practitioner(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    """Medico di base dell'assistito, 'COGNOME NOME'."""
    last = _text(dig(patient, "generalPractitioner.lastName"))
    first = _text(dig(patient, "generalPractitioner.firstName"))
    return " ".join(part for part in (last, first) if part) or None


def _residence_address(order: dict[str, Any], patient: dict[str, Any]) -> str | None:
    """Indirizzo di residenza seguito dal comune.

    Riproduce il contenuto che l'import Excel scriveva in ``postazione``
    (indirizzo + comune), che ora vive in una colonna sua. ``streetNumber``
    resta fuori: vale '-' su tutti i record e il civico è già in ``address``.
    """
    address = _text(dig(patient, "residence.address"))
    town = _text(dig(patient, "residence.town.name"))
    return " ".join(part for part in (address, town) if part) or None


# ---------- mapping ----------
# L'ordine replica quello di SCHEMA in src/utils/database.py.

MAPPING: tuple[FieldMap, ...] = (
    FieldMap(
        "id", Coverage.DIRECT, ("id",), _order_id,
        note="id dell'ordine SORESA. Chiave primaria DB = (id, scheduledDate).",
        verify=True,
    ),
    FieldMap("patientFirstName", Coverage.DIRECT, ("patientFirstName",),
             lambda o, p: _text(o.get("patientFirstName"))),
    FieldMap("patientLastName", Coverage.DIRECT, ("patientLastName",),
             lambda o, p: _text(o.get("patientLastName"))),
    FieldMap("patientCode", Coverage.DIRECT, ("patient.code",),
             lambda o, p: _text(dig(o, "patient.code")),
             note="Codice fiscale. È anche la chiave di join con l'anagrafica."),
    FieldMap("patientPhone", Coverage.DERIVED,
             ("patientPhoneNumber1", "patientPhoneNumber2", "booking.phoneNumber"),
             _patient_phone,
             note="Cascata 1° numero -> 2° numero -> numero della prenotazione."),
    FieldMap("patientEmail", Coverage.DIRECT, ("booking.email",),
             lambda o, p: _text(dig(o, "booking.email")),
             note="Email di chi ha prenotato: l'anagrafica non ne ha mai (0/34).",
             verify=True),
    FieldMap("patientSex", Coverage.DERIVED, ("patientSex.id",),
             lambda o, p: _text(dig(o, "patientSex.id")),
             note="M/F già pronto: non serve più derivarlo dal codice fiscale."),
    FieldMap("patientBirthDate", Coverage.DIRECT, ("patientBirthDate",),
             lambda o, p: _text(o.get("patientBirthDate")),
             note="Già in formato ISO YYYY-MM-DD."),
    FieldMap("comuneResidenza", Coverage.DIRECT, ("patients:residence.town.name",),
             lambda o, p: _text(dig(p, "residence.town.name")),
             note="Dall'anagrafica; residence e domicile coincidono su tutti i record."),
    FieldMap("indirizzoResidenza", Coverage.DERIVED,
             ("patients:residence.address", "patients:residence.town.name"),
             _residence_address,
             note="Indirizzo + comune, come stava in postazione. Il civico è già in address."),
    FieldMap("scheduledDate", Coverage.DERIVED, ("scheduledDateTime",), _scheduled_date,
             note="Sorgente in GMT: convertito a Europe/Rome (+2h estate, +1h inverno)."),
    FieldMap("executionUnit", Coverage.DIRECT, ("executionUnit.name",),
             lambda o, p: _text(dig(o, "executionUnit.name")),
             note="Alternativa: booking.diary.name (l'agenda, più granulare).",
             verify=True),
    FieldMap("productDescription", Coverage.DIRECT, ("product.name",),
             lambda o, p: _text(dig(o, "product.name")),
             note="product.description contiene anche il prefisso [codice]."),
    FieldMap("bookingStatus", Coverage.DIRECT, ("bookingStatus.name",),
             lambda o, p: _text(dig(o, "bookingStatus.name")),
             note="Con bookingStatusMask=1 vale sempre 'Prenotata'.",
             verify=True),
    FieldMap("payed", Coverage.DERIVED, ("payed",), _payed,
             note="Booleano sorgente -> 'pagato'/'non_pagato' (DB è TEXT)."),
    FieldMap("prescriptionAmount", Coverage.DERIVED, ("prescriptionAmount",), _amount,
             note="Importo ticket in euro. L'import Excel ci scrive l'NRE: divergenza da sanare.",
             verify=True),
    FieldMap("exemptionCode", Coverage.DIRECT, ("exemption.code",),
             lambda o, p: _text(dig(o, "exemption.code")),
             note="Identico a prescription.exemption.code."),
    FieldMap("attendingDoctor", Coverage.DERIVED,
             ("patients:generalPractitioner.lastName", "patients:generalPractitioner.firstName"),
             _general_practitioner,
             note="Medico di base dall'anagrafica: 31 medici distinti su 34 pazienti."),
    FieldMap("noteCup", Coverage.DIRECT, ("serviceNote",),
             lambda o, p: _text(o.get("serviceNote")),
             note="Nota della prenotazione, valorizzata di rado."),
    FieldMap("telefono", Coverage.DERIVED, ("patientPhoneNumber2", "booking.phoneNumber"),
             _other_phone,
             note="Recapito successivo della cascata, per non perderlo."),
    FieldMap("visitOutcomeAsl", Coverage.INTERNAL, (),
             note="Esito registrato dall'operatore ASL."),
    FieldMap("visitOutcomeCup", Coverage.DERIVED, ("overallStatus.name",),
             lambda o, p: _text(dig(o, "overallStatus.name")),
             note="Stato CUP dell'ordine; con mask 8/16 porterà l'esito reale.",
             verify=True),
    FieldMap("no_show", Coverage.COMPUTED, ("patientBirthDate", "scheduledDateTime", "id"),
             note="compute_no_show(age_at_appointment(record), seed=id) in ingestion."),
    FieldMap("shown", Coverage.INTERNAL, (), note="Flag presenza, gestito dall'operatore."),
    FieldMap("contacted", Coverage.INTERNAL, (), note="Flag contatto, gestito dall'operatore."),
    FieldMap("notes", Coverage.INTERNAL, ()),
    FieldMap("outcome", Coverage.INTERNAL, ()),
    FieldMap("outcome_reason", Coverage.INTERNAL, ()),
    FieldMap("postazione", Coverage.INTERNAL, (),
             note="Nasce vuota: l'indirizzo ha ora una colonna sua (indirizzoResidenza)."),
    FieldMap("alternativePhone", Coverage.INTERNAL, ()),
    FieldMap("alternativePhoneRef", Coverage.INTERNAL, ()),
    FieldMap("annotazioni", Coverage.INTERNAL, ()),
)

DB_COLUMNS: tuple[str, ...] = tuple(f.column for f in MAPPING)

# Percorsi della risposta letti dal mapping, per il calcolo dei campi inutilizzati.
MAPPED_SOURCES: frozenset[str] = frozenset(
    source for f in MAPPING for source in f.sources
)


def map_order(order: dict[str, Any], patient: dict[str, Any] | None = None) -> dict[str, Any]:
    """Traduce una prenotazione in una riga della tabella ``appointments``.

    ``patient`` è l'elemento ``content[0]`` della risposta ``/patients`` per lo
    stesso codice fiscale; se manca, le colonne che dipendono dall'anagrafica
    (residenza, medico di base) restano a None invece di far fallire il mapping.

    I campi ``COMPUTED``/``INTERNAL`` restano a None: no_show e contacted li
    valorizza ``sync.build_record``, il resto gli operatori.
    """
    anagrafica = patient or {}
    return {f.column: (f.extract(order, anagrafica) if f.extract else None) for f in MAPPING}


def patient_content(response: dict[str, Any]) -> dict[str, Any]:
    """Estrae l'anagrafica da una risposta ``/patients`` ({} se vuota)."""
    content = response.get("content") or []
    return content[0] if content else {}


def leaf_paths(record: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Appiattisce un record in {path puntato: valore foglia}."""
    flat: dict[str, Any] = {}
    for key, value in record.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(leaf_paths(value, path))
        else:
            flat[path] = value
    return flat
