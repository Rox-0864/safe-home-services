from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime
from sqlmodel import JSON, Field, SQLModel


class BookingStatus(str, Enum):
    PENDIENTE_PAGO = "PENDIENTE_PAGO"
    PENDIENTE_APROBACION = "PENDIENTE_APROBACION"
    CONFIRMADA = "CONFIRMADA"
    RECHAZADA = "RECHAZADA"
    COMPLETADA = "COMPLETADA"
    RETENIDO = "RETENIDO"


class PaymentStatus(str, Enum):
    PENDIENTE = "PENDIENTE"
    PAGADO = "PAGADO"
    EXPIRADO = "EXPIRADO"
    CANCELADO = "CANCELADO"


class ProviderDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    __tablename__ = "providers"

    id: str = Field(primary_key=True)
    name: str
    service: str
    rating: float
    verified: bool
    zip_codes: list[str] = Field(default_factory=list, sa_type=JSON)
    phone: str
    years_experience: int
    has_insurance: bool
    completed_jobs: int
    trust_score: float
    lat: float | None = None
    lng: float | None = None
    service_area_km: float = 10.0
    address_formatted: str | None = None


class BookingDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    __tablename__ = "bookings"

    id: str = Field(primary_key=True)
    user_id: str
    provider_id: str
    service: str
    description: str
    status: str
    scheduled_date: str
    scheduled_time: str
    amount: float
    escrow_held: bool
    address_id: str | None = Field(default=None, foreign_key="user_addresses.id")


class PaymentDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    """Cobro CoDi asociado a una reserva.

    El dinero se liquida directo a la cuenta del proveedor (`bank_account_id`);
    la plataforma nunca custodia fondos.
    """

    __tablename__ = "payments"

    booking_id: str = Field(primary_key=True, foreign_key="bookings.id")
    provider_id: str
    amount: float
    currency: str = "MXN"
    concept: str
    num_ref: str
    pey_qr_id: str = Field(index=True)
    qr_string: str
    qr_image_b64: str | None = None
    status: str = PaymentStatus.PENDIENTE
    transaction_id: str | None = Field(default=None, index=True)
    bank_account_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.now, sa_type=DateTime)
    expires_at: datetime | None = Field(default=None, sa_type=DateTime)
    paid_at: datetime | None = Field(default=None, sa_type=DateTime)


class ProviderPaymentAccountDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    """Cuenta bancaria (CLABE) registrada en pey para recibir pagos de un proveedor."""

    __tablename__ = "provider_payment_accounts"

    provider_id: str = Field(primary_key=True, foreign_key="providers.id")
    bank_account_id: str
    alias: str | None = None
    clabe_last4: str | None = None
    codi_status: str | None = None
    created_at: datetime = Field(default_factory=datetime.now, sa_type=DateTime)


class WebhookEventDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    """Registro de webhooks recibidos para deduplicar entregas (idempotencia)."""

    __tablename__ = "webhook_events"

    id: str = Field(primary_key=True)
    type: str
    transaction_id: str | None = Field(default=None, index=True)
    received_at: datetime = Field(default_factory=datetime.now, sa_type=DateTime)
    payload: str


class SafetyCheckInDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    __tablename__ = "safety_checkins"

    booking_id: str = Field(primary_key=True)
    provider_id: str
    check_in_time: datetime = Field(sa_type=DateTime)
    check_out_time: datetime | None = Field(default=None, sa_type=DateTime)
    selfie_confirmed: bool
    location_verified: bool
    trusted_contact_notified: bool


class UserAddressDB(SQLModel, table=True):
    # Idempotente ante hot-reload de Streamlit/ADK: redefinir la tabla
    __table_args__ = {"extend_existing": True}
    __tablename__ = "user_addresses"

    id: str = Field(primary_key=True)
    user_id: str
    calle: str
    numero_exterior: str | None = None
    numero_interior: str | None = None
    colonia: str
    ciudad: str
    estado: str
    zip_code: str
    pais: str = "México"
    lat: float | None = None
    lng: float | None = None
    formatted_address: str | None = None
    place_id: str | None = None
    is_verified: bool = False
    created_at: datetime = Field(default_factory=datetime.now, sa_type=DateTime)
