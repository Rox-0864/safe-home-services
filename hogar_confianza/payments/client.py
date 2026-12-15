"""Cliente HTTP mínimo para la API pública de pey (solo lo que usa la app)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import requests

from hogar_confianza.payments.config import MIN_QR_EXPIRATION_SECONDS, PeyConfig

logger = logging.getLogger(__name__)

MAX_CONCEPT_LENGTH = 40


class PeyApiError(RuntimeError):
    """Error devuelto por la API de pey o por la red."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        retriable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retriable = retriable


class PeyValidationError(ValueError):
    """El payload no cumple las reglas locales antes de llamar a la API."""


@dataclass(frozen=True)
class CodiQr:
    id: str
    qr_string: str
    qr_image_b64: str | None = None


@dataclass(frozen=True)
class PeyTransaction:
    id: str
    status: str
    amount: float
    currency: str | None = None
    payment_method: str | None = None
    payable_type: str | None = None
    payable_id: str | None = None
    description: str | None = None
    date_created: int | None = None
    date_paid: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_paid(self) -> bool:
        return self.status.upper() == "PAID"


@dataclass(frozen=True)
class PeyBankAccount:
    id: str
    codi_status: str | None = None
    alias: str | None = None
    name: str | None = None
    clabe: str | None = None
    entity: str | None = None


def _extract_error(payload: Any, fallback: str) -> tuple[str, str | None]:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or fallback), error.get("code")
        if isinstance(error, str):
            return error, None
        if "message" in payload:
            return str(payload["message"]), payload.get("code")
    return fallback, None


class PeyClient:
    """Cliente sincrónico; la app usa SQLModel sincrónico y Streamlit."""

    def __init__(self, config: PeyConfig | None = None, session: requests.Session | None = None) -> None:
        self.config = config or PeyConfig.from_env()
        self._session = session or requests.Session()

    # --- helpers -----------------------------------------------------
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        retry: bool = False,
    ) -> Any:
        if not self.config.configured:
            raise PeyApiError("PEY_API_KEY no está configurada", code="missing_api_key")

        url = f"{self.config.base_url}{path}"
        attempts = 2 if retry else 1
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                response = self._session.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json_body,
                    timeout=self.config.timeout_seconds,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt < attempts:
                    continue
                raise PeyApiError(f"No se pudo contactar a pey: {exc}", retriable=True) from exc

            if response.status_code >= 400:
                try:
                    payload = response.json()
                except ValueError:
                    payload = {"raw": response.text[:300]}
                message, code = _extract_error(payload, f"HTTP {response.status_code}")
                retriable = response.status_code == 429 or response.status_code >= 500
                if retriable and attempt < attempts:
                    continue
                raise PeyApiError(
                    message,
                    status_code=response.status_code,
                    code=code,
                    retriable=retriable,
                )

            if not response.content:
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise PeyApiError("Respuesta no-JSON de pey", status_code=response.status_code) from exc

        raise PeyApiError(f"No se pudo contactar a pey: {last_error}", retriable=True)

    # --- CoDi --------------------------------------------------------
    def create_codi_qr(
        self,
        *,
        amount: float,
        concept: str | None = None,
        expiration: int | None = None,
        num_ref: str | None = None,
        bank_account_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        generate_image: bool = True,
    ) -> CodiQr:
        if amount is None or amount < 0:
            raise PeyValidationError("amount debe ser >= 0")

        payload: dict[str, Any] = {"amount": round(float(amount), 2), "generateImage": generate_image}

        if concept is not None:
            if len(concept) > MAX_CONCEPT_LENGTH:
                raise PeyValidationError(f"concept admite máximo {MAX_CONCEPT_LENGTH} caracteres")
            payload["concept"] = concept

        if expiration is not None:
            if expiration != 0 and expiration < MIN_QR_EXPIRATION_SECONDS:
                raise PeyValidationError(
                    f"expiration debe ser 0 o >= {MIN_QR_EXPIRATION_SECONDS} segundos"
                )
            payload["expiration"] = expiration

        if num_ref is not None:
            if not (1 <= len(num_ref) <= 7 and num_ref.isdigit()):
                raise PeyValidationError("numRef debe tener de 1 a 7 dígitos")
            payload["numRef"] = num_ref

        if bank_account_id:
            payload["bankAccountId"] = bank_account_id

        if metadata:
            payload["metadata"] = metadata

        data = self._request("POST", "/codi/qr", json_body=payload) or {}
        qr_string = data.get("qrString")
        qr_id = data.get("id")
        if not qr_id or not qr_string:
            raise PeyApiError("Respuesta de /codi/qr sin id o qrString", status_code=201)

        return CodiQr(id=str(qr_id), qr_string=str(qr_string), qr_image_b64=data.get("qrImage"))

    def get_qr_transactions(self, qr_id: str) -> list[PeyTransaction]:
        data = self._request("GET", f"/transaction/codi/qr/{qr_id}", retry=True) or {}
        items = data.get("items") or []
        return [self._parse_transaction(item) for item in items if isinstance(item, dict)]

    def get_transaction(self, transaction_id: str) -> PeyTransaction:
        data = self._request("GET", f"/transaction/{transaction_id}", retry=True) or {}
        return self._parse_transaction(data)

    # --- cuentas bancarias -------------------------------------------
    def register_bank_account(
        self,
        *,
        alias: str,
        name: str,
        clabe: str,
        entity: str = "PERSON",
        tax_id: str | None = None,
    ) -> PeyBankAccount:
        if not (len(clabe) == 18 and clabe.isdigit()):
            raise PeyValidationError("clabe debe tener exactamente 18 dígitos")
        if entity not in {"PERSON", "BUSINESS"}:
            raise PeyValidationError("entity debe ser PERSON o BUSINESS")

        payload: dict[str, Any] = {"alias": alias, "name": name, "clabe": clabe, "entity": entity}
        if tax_id:
            payload["taxId"] = tax_id

        data = self._request("POST", "/bank-account", json_body=payload) or {}
        return self._parse_bank_account(data)

    def get_bank_account(self, bank_account_id: str) -> PeyBankAccount:
        data = self._request("GET", f"/bank-account/{bank_account_id}", retry=True) or {}
        return self._parse_bank_account(data)

    # --- parsing -----------------------------------------------------
    @staticmethod
    def _parse_transaction(data: dict[str, Any]) -> PeyTransaction:
        return PeyTransaction(
            id=str(data.get("id", "")),
            status=str(data.get("status", "PENDING")),
            amount=float(data.get("amount") or 0),
            currency=data.get("currency"),
            payment_method=data.get("paymentMethod"),
            payable_type=data.get("payableType"),
            payable_id=data.get("payableId"),
            description=data.get("description"),
            date_created=data.get("dateCreated"),
            date_paid=data.get("datePaid"),
            metadata=data.get("metadata") or {},
        )

    @staticmethod
    def _parse_bank_account(data: dict[str, Any]) -> PeyBankAccount:
        return PeyBankAccount(
            id=str(data.get("id", "")),
            codi_status=data.get("codiStatus"),
            alias=data.get("alias"),
            name=data.get("name"),
            clabe=data.get("clabe"),
            entity=data.get("entity"),
        )
