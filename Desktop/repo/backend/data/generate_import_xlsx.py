"""Generate a sample appointments Excel matching template_import.csv.

Produces ~100 rows with the same columns and meaning as the CSV template:
patient identity, a telemedicine execution unit, the booked visit, its
status, and billing/exemption info. Run from anywhere:

    uv run python data/generate_import_xlsx.py
"""

import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

from openpyxl import Workbook

OUTPUT = Path(__file__).resolve().parent / "appointments.xlsx"

HEADERS = [
    "id",
    "patientFirstName",
    "patientLastName",
    "patientCode",
    "patientPhone",
    "patientEmail",
    "patientSex",
    "patientBirthDate",
    "scheduledDate",
    "executionUnit",
    "productDescription",
    "bookingStatus",
    "payed",
    "prescriptionAmount",
    "exemptionCode",
]

FIRST_NAMES_M = [
    "Mario",
    "Giuseppe",
    "Francesco",
    "Antonio",
    "Salvatore",
    "Paolo",
    "Giovanni",
    "Vincenzo",
    "Raffaele",
    "Luigi",
    "Pasquale",
    "Carmine",
    "Domenico",
    "Alfonso",
    "Gennaro",
    "Ciro",
    "Andrea",
    "Roberto",
]
FIRST_NAMES_F = [
    "Anna",
    "Lucia",
    "Rosa",
    "Carmela",
    "Maria",
    "Teresa",
    "Concetta",
    "Filomena",
    "Angela",
    "Giuseppina",
    "Antonietta",
    "Rita",
    "Assunta",
    "Immacolata",
    "Carla",
    "Elena",
    "Sara",
    "Valentina",
]
LAST_NAMES = [
    "Rossi",
    "Bianchi",
    "Verdi",
    "Esposito",
    "Romano",
    "Marino",
    "Ferrara",
    "De Luca",
    "Conte",
    "Gallo",
    "Ricci",
    "Vitale",
    "Sorrentino",
    "Amato",
    "Pellegrino",
    "Coppola",
    "Santoro",
    "Russo",
    "Greco",
    "Barbato",
    "Cimmino",
    "Fontana",
    "Longo",
    "Mancini",
]

# Comune-of-birth codes used as the CF place token.
BIRTH_PLACES = ["H703", "F839", "H501", "B963", "A509", "C129"]

EXECUTION_UNITS = [
    "TELEMEDICINA SALERNO",
    "TELEMEDICINA NOCERA",
    "TELEMEDICINA BATTIPAGLIA",
]
PRODUCTS = [
    "VISITA CARDIOLOGICA DI CONTROLLO",
    "VISITA DERMATOLOGICA DI CONTROLLO",
    "VISITA PNEUMOLOGICA",
    "VISITA ENDOCRINOLOGICA",
    "VISITA NEUROLOGICA",
    "VISITA DIABETOLOGICA",
    "VISITA GERIATRICA",
]
BOOKING_STATUSES = ["Prenotata", "Erogato", "Non erogato"]
EXEMPTION_CODES = ["NE00", "E01", "E02"]

# CF month letters, index 1..12 -> letter.
CF_MONTHS = "ABCDEHLMPRST"
VOWELS = set("AEIOU")


def _cf_letters(text: str, count: int = 3) -> str:
    """Take consonants first then vowels, padded with X, like a real CF token."""
    letters = [c for c in text.upper() if c.isalpha()]
    consonants = [c for c in letters if c not in VOWELS]
    vowels = [c for c in letters if c in VOWELS]
    picked = (consonants + vowels + ["X", "X", "X"])[:count]
    return "".join(picked)


def fake_codice_fiscale(
    first: str, last: str, sex: str, birth: date, rng: random.Random
) -> str:
    """Build a plausible (not officially valid) codice fiscale."""
    surname = _cf_letters(last)
    name = _cf_letters(first)
    year = f"{birth.year % 100:02d}"
    month = CF_MONTHS[birth.month - 1]
    day = birth.day + (40 if sex == "F" else 0)
    place = rng.choice(BIRTH_PLACES)
    check = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    return f"{surname}{name}{year}{month}{day:02d}{place}{check}"


def random_birth_date(rng: random.Random) -> date:
    """A birth date for someone aged ~30-85 (relative to mid-2026)."""
    age = rng.randint(30, 85)
    start = date(2026 - age, 1, 1)
    return start + timedelta(days=rng.randint(0, 364))


RANGE_START = date(2026, 5, 1)
RANGE_END = date(2026, 6, 30)


def random_schedule(rng: random.Random, past: bool) -> datetime:
    """An appointment on the hour 09-17, within May-June 2026.

    ``past`` forces the date before today (so it counts as a past appointment),
    otherwise it lands on today or later. The split is relative to today so the
    generated data always contains both past and upcoming appointments.
    """
    today = date.today()
    if past:
        start, end = RANGE_START, min(today - timedelta(days=1), RANGE_END)
    else:
        start, end = max(today, RANGE_START), RANGE_END
    span = max((end - start).days, 0)
    day = start + timedelta(days=rng.randint(0, span))
    return datetime.combine(day, time(hour=rng.randint(9, 17)))


def make_email(first: str, last: str, seen: dict[str, int]) -> str:
    """Build an email for every patient, disambiguated when names repeat."""
    handle = f"{first}.{last}".lower().replace(" ", "").replace("'", "")
    count = seen.get(handle, 0)
    seen[handle] = count + 1
    suffix = "" if count == 0 else str(count + 1)
    return f"{handle}{suffix}@email.it"


def generate_rows(n: int, rng: random.Random) -> list[list]:
    rows = []
    seen_emails: dict[str, int] = {}
    for i in range(n):
        sex = rng.choice(["M", "F"])
        first = rng.choice(FIRST_NAMES_M if sex == "M" else FIRST_NAMES_F)
        last = rng.choice(LAST_NAMES)
        birth = random_birth_date(rng)
        status = rng.choices(BOOKING_STATUSES, weights=[6, 3, 1])[0]
        exemption = rng.choices(EXEMPTION_CODES, weights=[7, 2, 1])[0]
        # Exempt patients often pay nothing; everyone else pays the ticket.
        amount = 0.0 if (exemption != "NE00" and rng.random() < 0.5) else 36.15
        # Delivered visits are paid; pending/no-show may or may not be.
        payed = True if status == "Erogato" else rng.random() < 0.5

        rows.append(
            [
                1706001 + i,
                first,
                last,
                fake_codice_fiscale(first, last, sex, birth, rng),
                f"3{rng.randint(20, 49)}{rng.randint(1000000, 9999999)}",
                make_email(first, last, seen_emails),
                sex,
                birth.isoformat(),
                # Alternate rows past/future so both are always represented.
                random_schedule(rng, past=(i % 2 == 0)).strftime("%Y-%m-%dT%H:%M:%S"),
                rng.choice(EXECUTION_UNITS),
                rng.choice(PRODUCTS),
                status,
                "true" if payed else "false",
                amount,
                exemption,
            ]
        )
    return rows


def main(n: int = 100) -> None:
    rng = random.Random(42)  # deterministic output across runs
    wb = Workbook()
    sheet = wb.active
    sheet.title = "appointments"
    sheet.append(HEADERS)
    for row in generate_rows(n, rng):
        sheet.append(row)
    wb.save(OUTPUT)
    print(f"Wrote {n} rows to {OUTPUT}")


if __name__ == "__main__":
    main()
