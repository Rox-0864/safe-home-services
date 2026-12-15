from google.adk import Agent

from hogar_confianza._model import resolve_model_with_fallback
from hogar_confianza.i18n import get_prompt
from hogar_confianza.tools.payment_tools import check_codi_payment, create_codi_payment
from hogar_confianza.tools.provider_tools import (
    complete_service,
    create_booking,
    reject_booking,
)

booking_agent = Agent(
    name="booking_agent",
    model=resolve_model_with_fallback(),
    instruction=lambda _ctx: get_prompt("booking"),
    description=(
        "Gestiona reservas y cobros CoDi que se liquidan directo al proveedor. "
        "Nunca retiene ni dispersa dinero de terceros."
    ),
    tools=[create_booking, create_codi_payment, check_codi_payment, reject_booking, complete_service],
)
