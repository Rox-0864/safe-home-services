"""Utilidades de línea de comandos para configurar y probar la integración pey.

Ejemplos:
    python -m hogar_confianza.payments.cli register-bank-account \
        --clabe 012180015826225713 --name "Pruebas Pey" --alias "Cuenta de pruebas" --provider-id PROV-001

    python -m hogar_confianza.payments.cli create-qr --amount 0.01 --concept "Prueba CoDi"
    python -m hogar_confianza.payments.cli status --qr-id <IDC>
"""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

from dotenv import load_dotenv

from hogar_confianza.payments.client import PeyApiError, PeyClient
from hogar_confianza.payments.config import PeyConfig, PeyConfigError
from hogar_confianza.payments.service import PaymentService

load_dotenv()


def _client() -> PeyClient:
    return PeyClient(PeyConfig.from_env())


def cmd_register_bank_account(args: argparse.Namespace) -> int:
    if args.provider_id:
        row = PaymentService().register_provider_bank_account(
            args.provider_id,
            clabe=args.clabe,
            name=args.name,
            alias=args.alias,
            entity=args.entity,
            tax_id=args.tax_id,
        )
        print(json.dumps({
            "provider_id": row.provider_id,
            "bank_account_id": row.bank_account_id,
            "codi_status": row.codi_status,
            "clabe_last4": row.clabe_last4,
        }, indent=2, ensure_ascii=False))
        return 0

    account = _client().register_bank_account(
        alias=args.alias, name=args.name, clabe=args.clabe, entity=args.entity, tax_id=args.tax_id
    )
    print(json.dumps({
        "bank_account_id": account.id,
        "codi_status": account.codi_status,
        "alias": account.alias,
        "clabe_last4": (account.clabe or "")[-4:],
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_create_qr(args: argparse.Namespace) -> int:
    qr = _client().create_codi_qr(
        amount=args.amount,
        concept=args.concept,
        num_ref=args.num_ref,
        bank_account_id=args.bank_account_id,
        generate_image=not args.no_image,
    )
    print(json.dumps({"id": qr.id, "qrString": qr.qr_string}, indent=2, ensure_ascii=False))
    if qr.qr_image_b64:
        out = Path("artifacts")
        out.mkdir(exist_ok=True)
        path = out / f"pey-qr-{qr.id}.png"
        path.write_bytes(base64.b64decode(qr.qr_image_b64))
        print(f"PNG: {path}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    transactions = _client().get_qr_transactions(args.qr_id)
    print(json.dumps([
        {
            "id": tx.id,
            "status": tx.status,
            "amount": tx.amount,
            "date_paid": tx.date_paid,
        }
        for tx in transactions
    ], indent=2, ensure_ascii=False))
    return 0


def cmd_transaction(args: argparse.Namespace) -> int:
    tx = _client().get_transaction(args.id)
    print(json.dumps({
        "id": tx.id,
        "status": tx.status,
        "amount": tx.amount,
        "payment_method": tx.payment_method,
        "payable_type": tx.payable_type,
        "metadata": tx.metadata,
    }, indent=2, ensure_ascii=False, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CLI de la integración CoDi (pey)")
    sub = parser.add_subparsers(dest="command", required=True)

    register = sub.add_parser("register-bank-account", help="Registra una CLABE para recibir CoDi")
    register.add_argument("--clabe", required=True)
    register.add_argument("--name", required=True)
    register.add_argument("--alias", required=True)
    register.add_argument("--entity", choices=["PERSON", "BUSINESS"], default="PERSON")
    register.add_argument("--tax-id", default=None)
    register.add_argument("--provider-id", default=None, help="Asocia la cuenta a un proveedor local")
    register.set_defaults(func=cmd_register_bank_account)

    qr = sub.add_parser("create-qr", help="Crea un QR CoDi de prueba")
    qr.add_argument("--amount", type=float, required=True)
    qr.add_argument("--concept", default=None)
    qr.add_argument("--num-ref", default=None)
    qr.add_argument("--bank-account-id", default=None)
    qr.add_argument("--no-image", action="store_true")
    qr.set_defaults(func=cmd_create_qr)

    status = sub.add_parser("status", help="Lista las transacciones de un QR")
    status.add_argument("--qr-id", required=True)
    status.set_defaults(func=cmd_status)

    tx = sub.add_parser("transaction", help="Consulta una transacción por ID")
    tx.add_argument("--id", required=True)
    tx.set_defaults(func=cmd_transaction)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (PeyApiError, PeyConfigError) as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
