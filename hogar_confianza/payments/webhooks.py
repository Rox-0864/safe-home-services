"""Verificación de webhooks de pey (estándar Standard Webhooks) y parseo del evento."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any, Mapping

DEFAULT_TOLERANCE_SECONDS = 300
SECRET_PREFIX = "whsec_"


class WebhookVerificationError(ValueError):
    """La firma no es válida, falta un header o el timestamp está vencido."""


@dataclass(frozen=True)
class CodiQrPaymentEvent:
    webhook_id: str
    type: str
    transaction_id: str
    codi_qr_id: str
    amount: float
    date_paid: int | None = None
    concept: str | None = None
    num_ref: str | None = None
    bank_account_id: str | None = None
    api_key_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def metadata_value(self, key: str) -> str | None:
        """Busca en metadata y en metadata.externalMetadata (ambos formatos vistos en pey)."""
        nested = self.metadata.get("externalMetadata")
        if isinstance(nested, dict) and nested.get(key) is not None:
            return str(nested[key])
        value = self.metadata.get(key)
        return None if value is None else str(value)


def _header_map(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _decode_secret(secret: str) -> bytes:
    raw = secret[len(SECRET_PREFIX):] if secret.startswith(SECRET_PREFIX) else secret
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise WebhookVerificationError("El secreto del webhook no es base64 válido") from exc


def verify_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    secret: str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: int | None = None,
) -> None:
    """Valida la firma Standard Webhooks. Lanza WebhookVerificationError si no coincide."""
    if not secret:
        raise WebhookVerificationError("PEY_WEBHOOK_SECRET no está configurado")

    headers = _header_map(headers)
    msg_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signature_header = headers.get("webhook-signature")

    if not msg_id or not timestamp or not signature_header:
        raise WebhookVerificationError("Faltan headers webhook-id, webhook-timestamp o webhook-signature")

    try:
        timestamp_int = int(timestamp)
    except ValueError as exc:
        raise WebhookVerificationError("webhook-timestamp no es un entero") from exc

    current = int(time.time()) if now is None else int(now)
    if abs(current - timestamp_int) > tolerance_seconds:
        raise WebhookVerificationError("El webhook está fuera de la ventana de tolerancia")

    try:
        body = raw_body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WebhookVerificationError("El body del webhook no es UTF-8") from exc

    signed_content = f"{msg_id}.{timestamp}.{body}".encode("utf-8")
    expected = hmac.new(_decode_secret(secret), signed_content, hashlib.sha256).digest()

    for entry in signature_header.split():
        version, _, signature = entry.partition(",")
        if version != "v1" or not signature:
            continue
        try:
            provided = base64.b64decode(signature, validate=True)
        except (binascii.Error, ValueError):
            continue
        if hmac.compare_digest(expected, provided):
            return

    raise WebhookVerificationError("La firma del webhook no coincide")


def parse_payment_event(raw_body: bytes) -> CodiQrPaymentEvent:
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookVerificationError("El body del webhook no es JSON válido") from exc

    if not isinstance(payload, dict):
        raise WebhookVerificationError("El body del webhook debe ser un objeto JSON")

    event_type = payload.get("type")
    if event_type != "codi.qr.payment_received":
        raise WebhookVerificationError(f"Evento no soportado: {event_type!r}")

    transaction_id = payload.get("transactionId")
    codi_qr_id = payload.get("codiQrId")
    if not transaction_id or not codi_qr_id:
        raise WebhookVerificationError("El evento no incluye transactionId o codiQrId")

    try:
        amount = float(payload.get("amount"))
    except (TypeError, ValueError) as exc:
        raise WebhookVerificationError("El evento no incluye un amount válido") from exc

    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    return CodiQrPaymentEvent(
        webhook_id="",  # se completa con el header webhook-id en el handler
        type=str(event_type),
        transaction_id=str(transaction_id),
        codi_qr_id=str(codi_qr_id),
        amount=amount,
        date_paid=payload.get("datePaid"),
        concept=payload.get("concept"),
        num_ref=payload.get("numRef"),
        bank_account_id=payload.get("bankAccountId"),
        api_key_id=payload.get("apiKeyId"),
        metadata=metadata,
    )
