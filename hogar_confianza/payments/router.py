"""Endpoint de webhooks de pey (CoDi)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from hogar_confianza.payments.service import PaymentService
from hogar_confianza.payments.webhooks import WebhookVerificationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def get_payment_service() -> PaymentService:
    """Dependency inyectable; los tests la reemplazan con un servicio fake."""
    return PaymentService()


@router.post("/pey")
async def pey_webhook(
    request: Request,
    service: PaymentService = Depends(get_payment_service),
) -> dict:
    raw_body = await request.body()
    try:
        outcome = service.handle_webhook(raw_body, request.headers)
    except WebhookVerificationError as exc:
        logger.warning("Webhook de pey rechazado: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"received": True, "outcome": outcome}
