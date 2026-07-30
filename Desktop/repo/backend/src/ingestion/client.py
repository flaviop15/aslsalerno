"""Client HTTP per le API SORESA del CUP Campania.

Espone le due chiamate che servono all'ingestion:

    orders(giorno)          -> le prenotazioni in telemedicina di quel giorno
    patient(codice_fiscale) -> l'anagrafica dell'assistito

Il token OAuth dura pochi minuti e viene rinnovato da solo. Le richieste sono
ritentate sugli errori di rete: verso il gateway la connessione cade con una
certa regolarità.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from datetime import date
from types import TracebackType
from typing import Any, Self

import httpx

logger = logging.getLogger(__name__)

# Il token dichiara ~5 minuti di vita: lo si rinnova prima di arrivarci.
TOKEN_TTL_SECONDS = 240.0
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 2.0


@dataclass(frozen=True)
class SoresaEnvironment:
    """Parametri di un ambiente SORESA."""

    token_url: str
    api_base: str
    supply_mode_ids: str
    route_env: str
    route_app: str = "nghcupapi"


ENVIRONMENTS: dict[str, SoresaEnvironment] = {
    "prod": SoresaEnvironment(
        token_url="https://auth-sanita.cdp-sanita.soresa.it/auth/realms/prod/protocol/openid-connect/token",
        api_base="https://api-sanita.cdp-sanita.soresa.it/nghcupapi",
        supply_mode_ids="TM",
        route_env="prod",
    ),
    "collaudo": SoresaEnvironment(
        token_url="https://auth-sanita.cdp-sanita-coll.soresa.it/auth/realms/collaudo/protocol/openid-connect/token",
        api_base="https://api-collaudo.cdp-sanita-coll.soresa.it",
        supply_mode_ids="51",
        route_env="collaudo",
    ),
}


class SoresaConfigError(RuntimeError):
    """Configurazione mancante o incoerente."""


class SoresaClient:
    """Sessione autenticata verso SORESA. Usare come context manager."""

    def __init__(
        self,
        environment: SoresaEnvironment,
        client_id: str,
        client_secret: str,
        *,
        apikey: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._env = environment
        self._client_id = client_id
        self._client_secret = client_secret
        self._apikey = apikey
        self._http = httpx.Client(timeout=timeout)
        self._token: str = ""
        self._token_issued_at = 0.0

    # ---------- ciclo di vita ----------

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._http.close()

    @classmethod
    def from_environment(cls) -> SoresaClient:
        """Costruisce il client dalle variabili d'ambiente."""
        name = os.getenv("SORESA_ENV", "prod")
        if name not in ENVIRONMENTS:
            raise SoresaConfigError(
                f"SORESA_ENV={name!r} non valido (attesi: {', '.join(sorted(ENVIRONMENTS))})"
            )
        client_id = os.getenv("SORESA_CLIENT_ID") or os.getenv("CLIENT_ID")
        client_secret = os.getenv("SORESA_CLIENT_SECRET") or os.getenv("CLIENT_SECRET")
        if not client_id or not client_secret:
            raise SoresaConfigError("SORESA_CLIENT_ID/SORESA_CLIENT_SECRET non configurati")
        return cls(
            ENVIRONMENTS[name],
            client_id,
            client_secret,
            apikey=os.getenv("SORESA_APIKEY") or None,
            timeout=float(os.getenv("SORESA_TIMEOUT_SECONDS", "60")),
        )

    @property
    def supply_mode_ids(self) -> str:
        return self._env.supply_mode_ids

    # ---------- autenticazione ----------

    def _access_token(self) -> str:
        if self._token and time.monotonic() - self._token_issued_at < TOKEN_TTL_SECONDS:
            return self._token
        response = self._http.post(
            self._env.token_url,
            data={
                "grant_type": "client_credentials",
                "scope": "openid",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        self._token = str(response.json()["access_token"])
        self._token_issued_at = time.monotonic()
        return self._token

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._access_token()}",
            "X-apigw-route-env": self._env.route_env,
            "X-apigw-route-app": self._env.route_app,
            "Accept": "application/json",
        }
        if self._apikey:
            headers["apikey"] = self._apikey
        return headers

    # ---------- richieste ----------

    def _get(self, path: str, params: dict[str, str], *, label: str) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                response = self._http.get(
                    f"{self._env.api_base}{path}", params=params, headers=self._headers()
                )
                response.raise_for_status()
                payload: Any = response.json()
                return payload if isinstance(payload, dict) else {"content": payload}
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_error = exc
                # Un 401 può voler dire token scaduto in anticipo: si forza il rinnovo.
                if isinstance(exc, httpx.HTTPStatusError):
                    if exc.response.status_code == 401:
                        self._token = ""
                    elif exc.response.status_code < 500:
                        raise
                if attempt < RETRY_ATTEMPTS:
                    logger.warning(
                        "%s: tentativo %d/%d fallito (%s), riprovo",
                        label, attempt, RETRY_ATTEMPTS, type(exc).__name__,
                    )
                    time.sleep(RETRY_BACKOFF_SECONDS * attempt)
        assert last_error is not None
        raise last_error

    def orders(
        self,
        day: date,
        *,
        booking_status_mask: int = 1,
        worklist_type_id: int = 2,
        view: str = "ultraverbose",
    ) -> list[dict[str, Any]]:
        """Prenotazioni in telemedicina di un singolo giorno.

        L'API impone un giorno per chiamata: ``from`` e ``to`` devono coincidere.
        """
        iso = day.isoformat()
        payload = self._get(
            "/api/v3/system-apis/orders",
            {
                "supplyModeIds": self._env.supply_mode_ids,
                "fromScheduledDate": iso,
                "toScheduledDate": iso,
                "bookingStatusMask": str(booking_status_mask),
                "worklistTypeId": str(worklist_type_id),
                "view": view,
            },
            label=f"orders {iso}",
        )
        content = payload.get("content") or []
        return [record for record in content if isinstance(record, dict)]

    def patient(self, fiscal_code: str, *, view: str = "ultraverbose") -> dict[str, Any]:
        """Anagrafica di un assistito ({} se non trovato).

        ``fiscalCode`` è opzionale lato API: se malformato non produce un 404 ma
        una ricerca senza filtro, quindi viene validato qui.
        """
        code = fiscal_code.strip().upper()
        if len(code) != 16 or not code.isalnum():
            logger.warning("Codice fiscale non valido, anagrafica saltata: %r", fiscal_code)
            return {}
        payload = self._get(
            "/api/v3/system-apis/patients",
            {"fiscalCode": code, "view": view},
            label=f"patients {code[:6]}…",
        )
        content = payload.get("content") or []
        first = content[0] if content else {}
        return first if isinstance(first, dict) else {}
