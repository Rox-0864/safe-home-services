"""Herramientas de pago CoDi expuestas al agente de reservas."""

from __future__ import annotations

import json
import logging

from hogar_confianza.payments.client import PeyApiError
from hogar_confianza.payments.service import (
    PaymentNotConfigured,
    PaymentService,
    PaymentStateError,
    PaymentView,
)

logger = logging.getLogger(__name__)


def _service() -> PaymentService:
    return PaymentService()


def _error(code: str, message: str) -> str:
    return json.dumps({"ok": False, "error": code, "message": message}, ensure_ascii=False, indent=2)


def _view_payload(view: PaymentView, message: str) -> dict:
    payload = {
        "ok": True,
        "booking_id": view.booking_id,
        "payment_status": view.status,
        "amount": view.amount,
        "currency": "MXN",
        "qr_id": view.qr_id,
        "concept": view.concept,
        "expires_at": view.expires_at.isoformat() if view.expires_at else None,
        "transaction_id": view.transaction_id,
        "message": message,
    }
    return payload


def create_codi_payment(booking_id: str) -> str:
    """Genera (o reutiliza) el cobro CoDi de una reserva y devuelve el estado del pago.

    El código QR se muestra en el panel de reservas de la interfaz. No lo repitas
    como texto: indicá al usuario que escanee el QR con su app bancaria.

    Args:
        booking_id: ID de la reserva (por ejemplo "BK-20261214-A1B2C3").
    """
    try:
        view = _service().create_charge(booking_id)
    except PaymentNotConfigured as exc:
        return _error("payment_not_configured", str(exc))
    except PaymentStateError as exc:
        return _error("invalid_state", str(exc))
    except PeyApiError as exc:
        logger.warning("pey rechazó el cobro de %s: %s", booking_id, exc)
        return _error("pey_api_error", f"No se pudo generar el QR CoDi: {exc}")
    except Exception as exc:  # noqa: BLE001 - el agente necesita un error legible
        logger.exception("Error inesperado generando el cobro de %s", booking_id)
        return _error("unexpected_error", f"Error inesperado generando el cobro: {exc}")

    message = (
        f"Cobro CoDi listo por ${view.amount:,.2f} MXN. "
        "El QR está en el panel de reservas; se confirma automáticamente al pagar."
    )
    return json.dumps(_view_payload(view, message), ensure_ascii=False, indent=2)


def check_codi_payment(booking_id: str) -> str:
    """Consulta el estado del cobro CoDi de una reserva (polling de la API de pey).

    Args:
        booking_id: ID de la reserva.
    """
    try:
        view = _service().sync_charge(booking_id)
    except PaymentNotConfigured as exc:
        return _error("payment_not_configured", str(exc))
    except PaymentStateError as exc:
        return _error("invalid_state", str(exc))
    except PeyApiError as exc:
        logger.warning("No se pudo consultar el pago de %s: %s", booking_id, exc)
        return _error("pey_api_error", f"No se pudo consultar el pago: {exc}")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado consultando el pago de %s", booking_id)
        return _error("unexpected_error", f"Error inesperado consultando el pago: {exc}")

    if view.paid:
        message = f"Pago confirmado. Transacción {view.transaction_id}."
    else:
        message = f"El pago sigue {view.status or 'pendiente'}."
    return json.dumps(_view_payload(view, message), ensure_ascii=False, indent=2)
