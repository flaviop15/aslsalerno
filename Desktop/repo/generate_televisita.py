#!/usr/bin/env python3
"""
generate_televisita.py — fictitious daily visit data generator for 2025.

Edit DATA below, then run:
    pip install openpyxl
    python generate_televisita.py

Each output row is one working day (Mon–Sat) per (Unità Erogante, Prestazione).
Formula columns (E, F, H, I, J) use absolute references scoped to each
(Unità Erogante + Codice Prestazione + Month) block.
"""

import random
from datetime import date, timedelta

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

YEAR = 2025
OUTPUT = f"televisita_{YEAR}.xlsx"

# ─── Input data ──────────────────────────────────────────────────────────────
# (Unità Erogante, Codice Descrizione Prestazione, Totale Prestazioni Erogate)
DATA = [
    (
        "1 - DS 60 - NOCERA INF. - DR. ANDRIA GILDA FISIATRIA",
        "89010.033 VISITA DI CONTROLLO FISIATRICA",
        89,
    ),
    # Add more entries here, e.g.:
    # ("2 - DS 70 - SALERNO - DR. ROSSI MARIO CARDIOLOGIA", "89700.015 VISITA CARDIOLOGICA", 1500),
]


# ─── Helpers ─────────────────────────────────────────────────────────────────

def working_days_by_month(year):
    """Mon–Sat dates for each month of the year."""
    result = {}
    d = date(year, 1, 1)
    while d.year == year:
        if d.weekday() < 6:          # Mon=0 … Sat=5; Sun=6 → skip
            result.setdefault(d.month, []).append(d)
        d += timedelta(days=1)
    return result


def distribute_exact(total, n, rng):
    """
    Distribute `total` across `n` slots using random weights,
    guaranteeing the slots sum to exactly `total`.
    """
    if n == 0 or total == 0:
        return [0] * n
    weights = [rng.random() for _ in range(n)]
    s = sum(weights)
    scaled = [w / s * total for w in weights]
    floors = [int(x) for x in scaled]
    remainder = total - sum(floors)
    order = sorted(range(n), key=lambda i: -(scaled[i] - floors[i]))
    for i in order[:remainder]:
        floors[i] += 1
    return floors


# ─── Main ────────────────────────────────────────────────────────────────────

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

HEADERS = [
    "Unità Erogante",                         # A
    "Codice Descrizione Prestazione",          # B
    "Data",                                    # C
    "Totale Visite al Giorno",                 # D  ← raw value
    "% Saturazione Giornaliera",               # E  ← formula: D / MAX(block D)
    "Media Giornaliera Saturazione del Mese",  # F  ← formula: AVERAGE(block E)
    "Totale Visite Fisiche al Giorno",         # G  ← raw value
    "% Saturazione Visite Fisiche",            # H  ← formula: G / MAX(block G)
    "Media Saturazione Fisiche",               # I  ← formula: AVERAGE(block H)
    "Delta",                                   # J  ← formula: D - G
]

COL_WIDTHS = [45, 42, 12, 20, 24, 32, 26, 24, 24, 10]


def _write_header(ws):
    hfill = PatternFill("solid", fgColor="0057AD")
    ws.append(HEADERS)
    ws.row_dimensions[1].height = 36
    for col in range(1, len(HEADERS) + 1):
        c = ws.cell(1, col)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.fill = hfill
        c.alignment = Alignment(horizontal="center", wrap_text=True)
    for i, w in enumerate(COL_WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def main():
    days = working_days_by_month(YEAR)

    # Pre-generate all daily distributions so each entry is deterministic
    entries = []
    for unita, prest_full, totale_annuo in DATA:
        rng = random.Random(hash((unita, prest_full)) & 0xFFFF_FFFF)
        all_days = [d for m in range(1, 13) for d in days[m]]
        daily_totals  = distribute_exact(totale_annuo, len(all_days), rng)
        daily_fisiche = [int(v * rng.uniform(0.5, 0.9)) for v in daily_totals]
        entries.append((unita, prest_full, all_days, daily_totals, daily_fisiche))

    # One sheet per month
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    total_rows = 0
    for m in range(1, 13):
        ws = wb.create_sheet(title=MONTH_NAMES[m - 1])
        _write_header(ws)
        current_row = 2

        for unita, prest_full, all_days, daily_totals, daily_fisiche in entries:
            month_indices = [i for i, d in enumerate(all_days) if d.month == m]
            nd = len(month_indices)
            bs = current_row           # block start (inclusive)
            be = current_row + nd - 1  # block end   (inclusive)

            for flat_idx in month_indices:
                day = all_days[flat_idx]
                v   = daily_totals[flat_idx]
                f   = daily_fisiche[flat_idx]
                r   = current_row

                ws.cell(r, 1, unita)
                ws.cell(r, 2, prest_full)

                dc = ws.cell(r, 3, day)
                dc.number_format = "DD/MM/YYYY"

                ws.cell(r, 4, v)

                ec = ws.cell(r, 5, f"=IF(MAX($D${bs}:$D${be})=0,0,D{r}/MAX($D${bs}:$D${be}))")
                ec.number_format = "0.00%"

                fc = ws.cell(r, 6, f"=AVERAGE($E${bs}:$E${be})")
                fc.number_format = "0.00%"

                ws.cell(r, 7, f)

                hc = ws.cell(r, 8, f"=IF(MAX($G${bs}:$G${be})=0,0,G{r}/MAX($G${bs}:$G${be}))")
                hc.number_format = "0.00%"

                ic = ws.cell(r, 9, f"=AVERAGE($H${bs}:$H${be})")
                ic.number_format = "0.00%"

                ws.cell(r, 10, f"=D{r}-G{r}")

                current_row += 1

        total_rows += current_row - 2

    wb.save(OUTPUT)
    n_entries = len(DATA)
    print(f"✓  Saved  {OUTPUT}")
    print(f"   {total_rows} data rows  |  {n_entries} entr{'y' if n_entries==1 else 'ies'}  |  12 sheets (January–December)")


if __name__ == "__main__":
    main()
