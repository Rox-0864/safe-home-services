import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from hogar_confianza.database.engine import get_db_engine
from hogar_confianza.database.models import BookingDB, PaymentDB, PaymentStatus
from hogar_confianza.payments.client import CodiQr, PeyTransaction
from hogar_confianza.payments.config import PeyConfig
from hogar_confianza.payments.router import get_payment_service, router
from hogar_confianza.payments.service import (
    PaymentNotConfigured,
    PaymentService,
    PaymentStateError,
)
from hogar_confianza.payments.webhooks import (
    WebhookVerificationError,
    parse_payment_event,
    verify_webhook,
)
from hogar_confianza.tools.payment_tools import check_codi_payment, create_codi_payment
from hogar_confianza.tools.provider_tools import complete_service, create_booking, reject_booking

SECRET = "whsec_" + base64.b64encode(b"super-secret-key").decode()
WEBHOOK_TYPE = "codi.qr.payment_received"


class FakePeyClient:
    def __init__(self) -> None:
        self.qr_seq = 0
        self.created: list[dict] = []
        self.transactions: dict[str, list[PeyTransaction]] = {}

    def create_codi_qr(self, **kwargs) -> CodiQr:
        self.qr_seq += 1
        qr_id = f"QR{self.qr_seq}"
        self.created.append(kwargs)
        self.transactions[qr_id] = []
        return CodiQr(id=qr_id, qr_string='{"TYP":1}', qr_image_b64=None)

    def get_qr_transactions(self, qr_id: str) -> list[PeyTransaction]:
        return list(self.transactions.get(qr_id, []))

    def register_bank_account(self, **kwargs):
        raise AssertionError("no usado en estos tests")


def make_service(client: FakePeyClient, **overrides) -> PaymentService:
    values = {
        "api_key": "test-key",
        "webhook_secret": SECRET,
        "default_bank_account_id": "BA-TEST",
        "qr_expiration_seconds": 900,
    }
    values.update(overrides)
    return PaymentService(client=client, config=PeyConfig(**values))


def new_booking() -> str:
    payload = json.loads(create_booking(
        "PROV-001", "plomeria", "Fuga de agua", 150.0,
        "2026-12-20", "10:00", "Ana", "+525511111111",
    ))
    return payload["booking_id"]


def paid_transaction(qr_id: str, amount: float = 150.0) -> PeyTransaction:
    return PeyTransaction(
        id="TX-1", status="PAID", amount=amount, date_paid=int(time.time()), payable_id=qr_id
    )


def webhook_body(qr_id: str, tx_id: str = "TX-1", amount: float = 150.0) -> bytes:
    return json.dumps({
        "amount": amount,
        "apiKeyId": "key-1",
        "bankAccountId": "BA-TEST",
        "codiQrId": qr_id,
        "concept": "plomeria",
        "datePaid": int(time.time()),
        "metadata": {"externalMetadata": {"bookingId": "BK-TEST"}},
        "numRef": "123456",
        "transactionId": tx_id,
        "type": WEBHOOK_TYPE,
    }).encode("utf-8")


def sign(body: bytes, secret: str = SECRET, msg_id: str = "msg-1", timestamp: int | None = None) -> dict:
    ts = int(time.time()) if timestamp is None else timestamp
    key = base64.b64decode(secret[len("whsec_"):])
    signature = base64.b64encode(
        hmac.new(key, f"{msg_id}.{ts}.{body.decode()}".encode("utf-8"), hashlib.sha256).digest()
    ).decode()
    return {
        "webhook-id": msg_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": f"v1,{signature}",
    }


# --- firma -----------------------------------------------------------------

def test_verify_webhook_accepts_valid_signature():
    body = webhook_body("QR1")
    verify_webhook(body, sign(body), SECRET)


def test_verify_webhook_rejects_tampered_body():
    body = webhook_body("QR1")
    headers = sign(body)
    with pytest.raises(WebhookVerificationError):
        verify_webhook(body + b" ", headers, SECRET)


def test_verify_webhook_rejects_stale_timestamp():
    body = webhook_body("QR1")
    headers = sign(body, timestamp=int(time.time()) - 1000)
    with pytest.raises(WebhookVerificationError):
        verify_webhook(body, headers, SECRET)


def test_verify_webhook_requires_secret():
    body = webhook_body("QR1")
    with pytest.raises(WebhookVerificationError):
        verify_webhook(body, sign(body), "")


def test_parse_payment_event_reads_external_metadata():
    event = parse_payment_event(webhook_body("QR1"))
    assert event.type == WEBHOOK_TYPE
    assert event.transaction_id == "TX-1"
    assert event.metadata_value("bookingId") == "BK-TEST"


# --- creación del cobro ----------------------------------------------------

def test_create_charge_persists_qr_and_is_idempotent():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()

    first = service.create_charge(booking_id)
    second = service.create_charge(booking_id)

    assert first.status == PaymentStatus.PENDIENTE
    assert second.qr_id == first.qr_id
    assert len(client.created) == 1
    assert client.created[0]["bank_account_id"] == "BA-TEST"
    assert client.created[0]["metadata"]["bookingId"] == booking_id
    assert client.created[0]["amount"] == 150.0

    with Session(get_db_engine()) as session:
        assert session.get(BookingDB, booking_id).status == "PENDIENTE_PAGO"
        assert session.get(PaymentDB, booking_id) is not None


def test_create_charge_requires_api_key():
    service = make_service(FakePeyClient(), api_key="")
    with pytest.raises(PaymentNotConfigured):
        service.create_charge(new_booking())


def test_create_charge_without_bank_account_uses_api_key_default():
    client = FakePeyClient()
    service = make_service(client, default_bank_account_id=None)
    service.create_charge(new_booking())
    assert client.created[0]["bank_account_id"] is None


def test_expired_charge_is_regenerated():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    first = service.create_charge(booking_id)

    with Session(get_db_engine()) as session:
        payment = session.get(PaymentDB, booking_id)
        payment.expires_at = datetime.now() - timedelta(minutes=5)
        session.add(payment)
        session.commit()

    second = service.create_charge(booking_id)
    assert second.qr_id == "QR2"
    assert first.qr_id == "QR1"


def test_create_charge_rejects_cancelled_booking():
    service = make_service(FakePeyClient())
    booking_id = new_booking()
    reject_booking(booking_id)
    with pytest.raises(PaymentStateError):
        service.create_charge(booking_id)


# --- confirmación por polling ---------------------------------------------

def test_sync_charge_marks_booking_paid():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    client.transactions[charge.qr_id] = [paid_transaction(charge.qr_id)]

    view = service.sync_charge(booking_id)

    assert view.paid
    assert view.transaction_id == "TX-1"
    with Session(get_db_engine()) as session:
        assert session.get(BookingDB, booking_id).status == "CONFIRMADA"


def test_sync_charge_ignores_amount_mismatch():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    client.transactions[charge.qr_id] = [paid_transaction(charge.qr_id, amount=1.0)]

    view = service.sync_charge(booking_id)

    assert not view.paid
    with Session(get_db_engine()) as session:
        assert session.get(BookingDB, booking_id).status == "PENDIENTE_PAGO"


def test_sync_charge_requires_charge():
    service = make_service(FakePeyClient())
    with pytest.raises(PaymentStateError):
        service.sync_charge(new_booking())


# --- webhooks --------------------------------------------------------------

def test_webhook_applies_payment_and_is_idempotent():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    body = webhook_body(charge.qr_id)

    assert service.handle_webhook(body, sign(body, msg_id="msg-1")) == "applied"

    with Session(get_db_engine()) as session:
        assert session.get(BookingDB, booking_id).status == "CONFIRMADA"
        assert session.get(PaymentDB, booking_id).transaction_id == "TX-1"

    assert service.handle_webhook(body, sign(body, msg_id="msg-1")) == "duplicate"
    assert service.handle_webhook(body, sign(body, msg_id="msg-2")) == "duplicate"


def test_webhook_rejects_invalid_signature():
    service = make_service(FakePeyClient())
    booking_id = new_booking()
    service.create_charge(booking_id)
    body = webhook_body("QR1")
    headers = sign(body)
    headers["webhook-signature"] = "v1,AAAA"

    with pytest.raises(WebhookVerificationError):
        service.handle_webhook(body, headers)


def test_webhook_ignores_amount_mismatch():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    body = webhook_body(charge.qr_id, amount=0.5)

    assert service.handle_webhook(body, sign(body)) == "amount_mismatch"
    with Session(get_db_engine()) as session:
        assert session.get(BookingDB, booking_id).status == "PENDIENTE_PAGO"


def test_webhook_ignores_unknown_qr():
    service = make_service(FakePeyClient())
    body = webhook_body("QR-UNKNOWN")
    assert service.handle_webhook(body, sign(body)) == "unknown_qr"


# --- router ----------------------------------------------------------------

def test_router_accepts_valid_webhook_and_rejects_bad_signature():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    body = webhook_body(charge.qr_id)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_payment_service] = lambda: service
    http = TestClient(app)

    ok = http.post("/webhooks/pey", content=body, headers=sign(body, msg_id="m-1"))
    assert ok.status_code == 200
    assert ok.json()["outcome"] == "applied"

    bad = http.post("/webhooks/pey", content=body, headers={"webhook-id": "m-2"})
    assert bad.status_code == 400


# --- ciclo de vida ---------------------------------------------------------

def test_complete_service_after_payment():
    client = FakePeyClient()
    service = make_service(client)
    booking_id = new_booking()
    charge = service.create_charge(booking_id)
    client.transactions[charge.qr_id] = [paid_transaction(charge.qr_id)]
    service.sync_charge(booking_id)

    result = json.loads(complete_service(booking_id, True, True))
    assert result["status"] == "COMPLETADA"


def test_payment_tool_reports_missing_configuration(monkeypatch):
    monkeypatch.delenv("PEY_API_KEY", raising=False)
    result = json.loads(create_codi_payment("BK-20261214-ABC123"))
    assert result["ok"] is False
    assert result["error"] == "payment_not_configured"


def test_check_payment_tool_returns_error_without_charge():
    result = json.loads(check_codi_payment(new_booking()))
    assert result["ok"] is False
    assert result["error"] in {"invalid_state", "payment_not_configured"}
