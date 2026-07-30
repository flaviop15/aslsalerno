"""Recupero prenotazioni Televisita (SORESA) e salvataggio della risposta in JSON.

Esegue il flusso OAuth2 client_credentials, chiama l'endpoint
``GET /api/v3/system-apis/orders`` per un singolo giorno e scrive la risposta
grezza su file.

Uso:
    uv run --with httpx python fetch_orders.py --date 2026-03-23
    uv run --with httpx python fetch_orders.py --env collaudo --date 2026-03-23

Credenziali attese in ``.env`` (stessa cartella):
    CLIENT_ID=...
    CLIENT_SECRET=...
    SORESA_APIKEY=...        # opzionale: header 'apikey' per il gateway Kong di produzione
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


@dataclass(frozen=True)
class Environment:
    """Parametri di un ambiente SORESA (collaudo o produzione)."""

    token_url: str
    api_base: str
    supply_mode_ids: str
    route_env: str
    route_app: str = "nghcupapi"


ENVIRONMENTS: dict[str, Environment] = {
    "prod": Environment(
        token_url="https://auth-sanita.cdp-sanita.soresa.it/auth/realms/prod/protocol/openid-connect/token",
        api_base="https://api-sanita.cdp-sanita.soresa.it/nghcupapi",
        supply_mode_ids="TM",
        route_env="prod",
    ),
    "collaudo": Environment(
        token_url="https://auth-sanita.cdp-sanita-coll.soresa.it/auth/realms/collaudo/protocol/openid-connect/token",
        api_base="https://api-collaudo.cdp-sanita-coll.soresa.it",
        supply_mode_ids="51",
        route_env="collaudo",
    ),
}


def load_env(path: Path) -> dict[str, str]:
    """Carica un file .env minimale (KEY=VALUE per riga) in un dizionario."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def get_access_token(client: httpx.Client, env: Environment, client_id: str, client_secret: str) -> str:
    """Richiede un access token OAuth2 tramite il grant client_credentials."""
    response = client.post(
        env.token_url,
        data={
            "grant_type": "client_credentials",
            "scope": "openid",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    response.raise_for_status()
    return str(response.json()["access_token"])


def fetch_orders(
    client: httpx.Client,
    env: Environment,
    token: str,
    *,
    date: str,
    booking_status_mask: int,
    worklist_type_id: int,
    view: str,
    apikey: str | None,
) -> httpx.Response:
    """Chiama l'endpoint orders per un singolo giorno (from == to, come da spec)."""
    headers: dict[str, str] = {
        "Authorization": f"Bearer {token}",
        "X-apigw-route-env": env.route_env,
        "X-apigw-route-app": env.route_app,
        "Accept": "application/json",
    }
    if apikey:
        headers["apikey"] = apikey

    params: dict[str, str] = {
        "supplyModeIds": env.supply_mode_ids,
        "fromScheduledDate": date,
        "toScheduledDate": date,
        "bookingStatusMask": str(booking_status_mask),
        "worklistTypeId": str(worklist_type_id),
        "view": view,
    }
    return client.get(f"{env.api_base}/api/v3/system-apis/orders", params=params, headers=headers)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recupero prenotazioni Televisita SORESA -> JSON")
    parser.add_argument("--env", choices=sorted(ENVIRONMENTS), default="prod", help="Ambiente (default: prod)")
    parser.add_argument("--date", required=True, help="Giorno da interrogare, formato YYYY-MM-DD")
    parser.add_argument("--status-mask", type=int, default=1, help="bookingStatusMask (bitmask, default: 1=Prenotato)")
    parser.add_argument("--worklist", type=int, default=2, help="worklistTypeId (default: 2=Medico)")
    parser.add_argument("--view", default="normal", help="Parametro view (default: normal)")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE, help=f"File credenziali (default: {ENV_FILE.name} accanto allo script)")
    parser.add_argument("--out", type=Path, default=None, help="File di output (default: orders_<env>_<date>.json)")
    parser.add_argument("--timeout", type=float, default=45.0, help="Timeout richieste in secondi")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    env = ENVIRONMENTS[args.env]

    secrets = load_env(args.env_file)
    client_id = secrets.get("CLIENT_ID")
    client_secret = secrets.get("CLIENT_SECRET")
    apikey = secrets.get("SORESA_APIKEY")  # richiesto dal gateway Kong in produzione

    if not client_id or not client_secret:
        print(f"ERRORE: CLIENT_ID/CLIENT_SECRET mancanti in {args.env_file}", file=sys.stderr)
        return 2

    out_path = args.out or BASE_DIR / f"orders_{args.env}_{args.date}.json"

    with httpx.Client(timeout=args.timeout) as client:
        print(f"[1/2] Richiesta token OAuth2 ({args.env})...", file=sys.stderr)
        try:
            token = get_access_token(client, env, client_id, client_secret)
        except httpx.HTTPStatusError as exc:
            print(f"ERRORE autenticazione: HTTP {exc.response.status_code} {exc.response.text}", file=sys.stderr)
            return 1
        print("      token ottenuto.", file=sys.stderr)

        print(f"[2/2] GET orders per {args.date} (supplyModeIds={env.supply_mode_ids})...", file=sys.stderr)
        response = fetch_orders(
            client,
            env,
            token,
            date=args.date,
            booking_status_mask=args.status_mask,
            worklist_type_id=args.worklist,
            view=args.view,
            apikey=apikey,
        )

    print(f"      HTTP {response.status_code}", file=sys.stderr)

    try:
        payload: Any = response.json()
    except json.JSONDecodeError:
        payload = {"_nonJsonBody": response.text}

    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Risposta salvata in: {out_path}", file=sys.stderr)

    if response.status_code == 401 and not apikey:
        print(
            "\nNOTA: 401 dal gateway. In produzione serve l'header 'apikey' del consumer Kong.\n"
            "      Aggiungi 'SORESA_APIKEY=...' al .env quando Soresa te la fornisce.",
            file=sys.stderr,
        )

    return 0 if response.is_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
