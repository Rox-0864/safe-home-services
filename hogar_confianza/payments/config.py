"""Configuración de la integración pey, tomada solo de variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.pey.mx"
MIN_QR_EXPIRATION_SECONDS = 360


class PeyConfigError(RuntimeError):
    """Falta configuración obligatoria para hablar con la API de pey."""


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise PeyConfigError(f"{name} debe ser un entero, se recibió {raw!r}") from exc


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise PeyConfigError(f"{name} debe ser numérico, se recibió {raw!r}") from exc


@dataclass(frozen=True)
class PeyConfig:
    api_key: str = ""
    webhook_secret: str = ""
    base_url: str = DEFAULT_BASE_URL
    default_bank_account_id: str | None = None
    qr_expiration_seconds: int = 900
    timeout_seconds: float = 15.0

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def webhook_configured(self) -> bool:
        return bool(self.webhook_secret)

    @classmethod
    def from_env(cls) -> PeyConfig:
        expiration = _int_env("PEY_QR_EXPIRATION_SECONDS", 900)
        if expiration != 0 and expiration < MIN_QR_EXPIRATION_SECONDS:
            raise PeyConfigError(
                f"PEY_QR_EXPIRATION_SECONDS debe ser 0 o >= {MIN_QR_EXPIRATION_SECONDS} (recibido {expiration})"
            )
        return cls(
            api_key=(os.getenv("PEY_API_KEY") or "").strip(),
            webhook_secret=(os.getenv("PEY_WEBHOOK_SECRET") or "").strip(),
            base_url=(os.getenv("PEY_BASE_URL") or DEFAULT_BASE_URL).rstrip("/"),
            default_bank_account_id=(os.getenv("PEY_DEFAULT_BANK_ACCOUNT_ID") or "").strip() or None,
            qr_expiration_seconds=expiration,
            timeout_seconds=_float_env("PEY_TIMEOUT_SECONDS", 15.0),
        )
