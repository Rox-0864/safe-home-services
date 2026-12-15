"""Orquestación de cobros CoDi: crear el QR, confirmar el pago y actualizar la reserva."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from sqlmodel import Session, select

from hogar_confianza.database.engine import get_db_engine
from hogar_confianza.database.models import (
    BookingDB,
    BookingStatus,
    PaymentDB,
    PaymentStatus,
    ProviderPaymentAccountDB,
    WebhookEventDB,
)
from hogar_confianza.payments.client import PeyClient
from hogar_confianza.payments.config import PeyConfig
from hogar_confianza.payments.webhooks import (
    WebhookVerificationError,
    parse_payment_event,
    verify_webhook,
)

logger = logging.getLogger(__name__)

AMOUNT_TOLERANCE_MXN = 0.01
_CONCEPT_LIMIT = 40


class PaymentNotConfigured(RuntimeError):  # noqa: N818
    """Falta configuración para cobrar (API key o cuenta bancaria)."""


class PaymentStateError(RuntimeError):
    """La reserva o el cobro no están en un estado válido para la operación."""


@dataclass(frozen=True)
class PaymentView:
    booking_id: str
    status: str | None
    amount: float | None
    qr_id: str | None = None
    qr_string: str | None = None
    qr_image_b64: str | None = None
    concept: str | None = None
    expires_at: datetime | None = None
    transaction_id: str | None = None
    paid_at: datetime | None = None
    provider_id: str | None = None
    message: str = ""

    @property
    def paid(self) -> bool:
        return self.status == PaymentStatus.PAGADO


def _booking_to_view(booking: BookingDB, message: str = "") -> PaymentView:
    return PaymentView(
        booking_id=booking.id,
        status=None,
        amount=booking.amount,
        provider_id=booking.provider_id,
        message=message,
    )


def _payment_to_view(payment: PaymentDB | None, fallback: PaymentView | None = None) -> PaymentView:
    if payment is None:
        if fallback is None:
            raise PaymentStateError("No hay cobro registrado para esta reserva")
        return fallback
    return PaymentView(
        booking_id=payment.booking_id,
        status=payment.status,
        amount=payment.amount,
        qr_id=payment.pey_qr_id,
        qr_string=payment.qr_string,
        qr_image_b64=payment.qr_image_b64,
        concept=payment.concept,
        expires_at=payment.expires_at,
        transaction_id=payment.transaction_id,
        paid_at=payment.paid_at,
        provider_id=payment.provider_id,
        message="Pago confirmado" if payment.status == PaymentStatus.PAGADO else "Esperando pago",
    )


def _num_ref_for(booking_id: str) -> str:
    digits = re.sub(r"\D", "", booking_id)
    if not digits:
        return "0"
    return digits[-7:]


class PaymentService:
    """Servicio sincrónico, apto para Streamlit, FastAPI y los tools del agente."""

    def __init__(
        self,
        client: PeyClient | None = None,
        config: PeyConfig | None = None,
        engine: Any = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._config = config or PeyConfig.from_env()
        self._client = client
        self._engine = engine
        self._now = now

    @property
    def config(self) -> PeyConfig:
        return self._config

    @property
    def client(self) -> PeyClient:
        if self._client is None:
            self._client = PeyClient(self._config)
        return self._client

    def _session(self) -> Session:
        return Session(self._engine if self._engine is not None else get_db_engine())

    # --- lectura -----------------------------------------------------
    def get_payment(self, booking_id: str) -> PaymentView | None:
        with self._session() as session:
            booking = session.get(BookingDB, booking_id)
            if booking is None:
                return None
            payment = session.get(PaymentDB, booking_id)
            if payment is None:
                return _booking_to_view(booking, message="Sin cobro generado")
            return _payment_to_view(payment)

    # --- creación del cobro -----------------------------------------
    def create_charge(self, booking_id: str) -> PaymentView:
        if not self._config.configured:
            raise PaymentNotConfigured(
                "Falta PEY_API_KEY. Configurá la API key de pey para generar cobros CoDi reales."
            )

        with self._session() as session:
            booking = session.get(BookingDB, booking_id)
            if booking is None:
                raise PaymentStateError(f"Reserva {booking_id} no encontrada")
            if booking.status in (BookingStatus.RECHAZADA, BookingStatus.COMPLETADA):
                raise PaymentStateError(f"La reserva {booking_id} está {booking.status}; no admite cobros")

            existing = session.get(PaymentDB, booking_id)
            now = self._now()
            if existing is not None:
                if existing.status == PaymentStatus.PAGADO:
                    return _payment_to_view(existing)
                if existing.status == PaymentStatus.PENDIENTE and (
                    existing.expires_at is None or existing.expires_at > now
                ):
                    return _payment_to_view(existing)

            bank_account_id = self._resolve_bank_account(session, booking.provider_id)
            amount = round(float(booking.amount), 2)
            if amount <= 0:
                raise PaymentStateError("El monto de la reserva debe ser mayor a 0 para cobrar")

            provider_id = booking.provider_id
            service = booking.service
            expires_at = (
                now + timedelta(seconds=self._config.qr_expiration_seconds)
                if self._config.qr_expiration_seconds > 0
                else None
            )
            concept = f"{service} {booking_id}"[:_CONCEPT_LIMIT]

        # La llamada de red va fuera de la sesión de base de datos.
        qr = self.client.create_codi_qr(
            amount=amount,
            concept=concept,
            expiration=self._config.qr_expiration_seconds,
            num_ref=_num_ref_for(booking_id),
            bank_account_id=bank_account_id,
            metadata={"bookingId": booking_id, "providerId": provider_id},
            generate_image=True,
        )

        with self._session() as session:
            booking = session.get(BookingDB, booking_id)
            if booking is None:
                raise PaymentStateError(f"Reserva {booking_id} no encontrada")

            payment = session.get(PaymentDB, booking_id) or PaymentDB(
                booking_id=booking_id,
                provider_id=provider_id,
                amount=amount,
                concept=concept,
                num_ref=_num_ref_for(booking_id),
                pey_qr_id=qr.id,
                qr_string=qr.qr_string,
            )
            payment.provider_id = provider_id
            payment.amount = amount
            payment.concept = concept
            payment.num_ref = _num_ref_for(booking_id)
            payment.pey_qr_id = qr.id
            payment.qr_string = qr.qr_string
            payment.qr_image_b64 = qr.qr_image_b64
            payment.status = PaymentStatus.PENDIENTE
            payment.transaction_id = None
            payment.paid_at = None
            payment.bank_account_id = bank_account_id
            payment.created_at = now
            payment.expires_at = expires_at

            booking.status = BookingStatus.PENDIENTE_PAGO
            session.add(payment)
            session.add(booking)
            session.commit()
            session.refresh(payment)
            return _payment_to_view(payment)

    def _resolve_bank_account(self, session: Session, provider_id: str) -> str | None:
        """Cuenta que recibe el pago.

        Prioridad: cuenta registrada del proveedor → cuenta por defecto configurada →
        cuenta vinculada a la API key (pey omite bankAccountId). En producción, cada
        proveedor debe tener su propia cuenta para no concentrar pagos de terceros.
        """
        account = session.get(ProviderPaymentAccountDB, provider_id)
        if account is not None and account.bank_account_id:
            return account.bank_account_id
        if self._config.default_bank_account_id:
            return self._config.default_bank_account_id
        logger.warning(
            "Proveedor %s sin cuenta bancaria registrada; el cobro usará la cuenta vinculada a la API key",
            provider_id,
        )
        return None

    # --- confirmación por polling ------------------------------------
    def sync_charge(self, booking_id: str) -> PaymentView:
        with self._session() as session:
            booking = session.get(BookingDB, booking_id)
            if booking is None:
                raise PaymentStateError(f"Reserva {booking_id} no encontrada")
            payment = session.get(PaymentDB, booking_id)
            if payment is None:
                raise PaymentStateError("La reserva todavía no tiene un cobro CoDi generado")
            if payment.status == PaymentStatus.PAGADO:
                return _payment_to_view(payment)
            qr_id = payment.pey_qr_id
            amount = payment.amount

        transactions = self.client.get_qr_transactions(qr_id)
        paid = next((tx for tx in transactions if tx.is_paid), None)

        with self._session() as session:
            payment = session.get(PaymentDB, booking_id)
            if payment is None:
                raise PaymentStateError("La reserva todavía no tiene un cobro CoDi generado")
            if payment.status == PaymentStatus.PAGADO:
                return _payment_to_view(payment)

            if paid is not None:
                if abs(float(paid.amount) - float(amount)) > AMOUNT_TOLERANCE_MXN:
                    logger.error(
                        "Pago con monto distinto para booking=%s: esperado=%.2f recibido=%.2f tx=%s",
                        booking_id,
                        amount,
                        paid.amount,
                        paid.id,
                    )
                else:
                    self._mark_paid(session, payment, paid.id, paid.date_paid)
                    session.commit()
                    session.refresh(payment)
                    return _payment_to_view(payment)

            if payment.expires_at is not None and self._now() > payment.expires_at:
                payment.status = PaymentStatus.EXPIRADO
                session.add(payment)
                session.commit()
                session.refresh(payment)

            return _payment_to_view(payment)

    # --- webhooks ----------------------------------------------------
    def handle_webhook(self, raw_body: bytes, headers: Mapping[str, str]) -> str:
        verify_webhook(raw_body, headers, self._config.webhook_secret)
        event = parse_payment_event(raw_body)

        header_map = {str(k).lower(): str(v) for k, v in headers.items()}
        webhook_id = header_map.get("webhook-id", "")
        if not webhook_id:
            raise WebhookVerificationError("Falta webhook-id")

        with self._session() as session:
            if session.get(WebhookEventDB, webhook_id) is not None:
                return "duplicate"

            already = session.exec(
                select(PaymentDB).where(PaymentDB.transaction_id == event.transaction_id)
            ).first()
            if already is not None and already.status == PaymentStatus.PAGADO:
                self._record_event(session, webhook_id, event, raw_body, "duplicate_transaction")
                session.commit()
                return "duplicate"

            payment = session.exec(
                select(PaymentDB).where(PaymentDB.pey_qr_id == event.codi_qr_id)
            ).first()
            if payment is None:
                self._record_event(session, webhook_id, event, raw_body, "unknown_qr")
                session.commit()
                logger.warning("Webhook para QR desconocido: %s", event.codi_qr_id)
                return "unknown_qr"

            if payment.status == PaymentStatus.PAGADO:
                self._record_event(session, webhook_id, event, raw_body, "already_paid")
                session.commit()
                return "already_paid"

            if abs(float(event.amount) - float(payment.amount)) > AMOUNT_TOLERANCE_MXN:
                self._record_event(session, webhook_id, event, raw_body, "amount_mismatch")
                session.commit()
                logger.error(
                    "Webhook con monto distinto para booking=%s: esperado=%.2f recibido=%.2f tx=%s",
                    payment.booking_id,
                    payment.amount,
                    event.amount,
                    event.transaction_id,
                )
                return "amount_mismatch"

            self._mark_paid(session, payment, event.transaction_id, event.date_paid)
            self._record_event(session, webhook_id, event, raw_body, "applied")
            session.commit()
            return "applied"

    def _mark_paid(
        self,
        session: Session,
        payment: PaymentDB,
        transaction_id: str,
        date_paid: int | None,
    ) -> None:
        paid_at = (
            datetime.fromtimestamp(int(date_paid)) if date_paid is not None else self._now()
        )
        payment.status = PaymentStatus.PAGADO
        payment.transaction_id = transaction_id
        payment.paid_at = paid_at
        session.add(payment)

        booking = session.get(BookingDB, payment.booking_id)
        if booking is not None and booking.status != BookingStatus.COMPLETADA:
            booking.status = BookingStatus.CONFIRMADA
            booking.escrow_held = False
            session.add(booking)

    @staticmethod
    def _record_event(
        session: Session,
        webhook_id: str,
        event,
        raw_body: bytes,
        outcome: str,
    ) -> None:
        session.add(
            WebhookEventDB(
                id=webhook_id,
                type=event.type,
                transaction_id=event.transaction_id,
                payload=raw_body.decode("utf-8", errors="replace")[:20000],
            )
        )
        logger.info("Webhook %s (%s) → %s", webhook_id, event.transaction_id, outcome)

    # --- ciclo de vida -----------------------------------------------
    def cancel_charge(self, booking_id: str) -> None:
        with self._session() as session:
            payment = session.get(PaymentDB, booking_id)
            if payment is not None and payment.status == PaymentStatus.PENDIENTE:
                payment.status = PaymentStatus.CANCELADO
                session.add(payment)
                session.commit()

    def register_provider_bank_account(
        self,
        provider_id: str,
        *,
        clabe: str,
        name: str,
        alias: str,
        entity: str = "PERSON",
        tax_id: str | None = None,
    ) -> ProviderPaymentAccountDB:
        account = self.client.register_bank_account(
            alias=alias, name=name, clabe=clabe, entity=entity, tax_id=tax_id
        )
        with self._session() as session:
            row = session.get(ProviderPaymentAccountDB, provider_id) or ProviderPaymentAccountDB(
                provider_id=provider_id,
                bank_account_id=account.id,
            )
            row.bank_account_id = account.id
            row.alias = account.alias or alias
            row.clabe_last4 = clabe[-4:]
            row.codi_status = account.codi_status
            session.add(row)
            session.commit()
            session.refresh(row)
            return row
