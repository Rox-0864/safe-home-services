from dotenv import load_dotenv
from google.adk import Agent

from hogar_confianza._model import resolve_model_with_fallback
from hogar_confianza.agents.booking import booking_agent
from hogar_confianza.agents.matching import matching_agent
from hogar_confianza.agents.safety import safety_agent
from hogar_confianza.database.engine import get_engine, init_db
from hogar_confianza.database.seed import seed_providers
from hogar_confianza.i18n import get_prompt, get_ui
from hogar_confianza.security.pii_redactor import SecurityScreen

load_dotenv()

_engine = get_engine()
init_db(_engine)
seed_providers(_engine)

SECURITY_SCREEN = SecurityScreen()


def before_model_callback(*, callback_context, llm_request):
    for msg in llm_request.contents or []:
        role = getattr(msg, 'role', None)
        if role != 'user' or not msg.parts:
            continue
        for part in msg.parts:
            text = getattr(part, 'text', None)
            if not text:
                continue
            result = SECURITY_SCREEN.process(text)
            if result["injection_detected"]:
                from google.adk.models.llm_response import LlmResponse
                from google.genai.types import Content, Part
                warning = f"🚨 **{get_ui('security_alert_title')}**: {get_ui('security_alert_msg')}"
                return LlmResponse(
                    content=Content(parts=[Part(text=warning)])
                )
            # Redactar PII antes de que el texto llegue al LLM
            part.text = result["redacted_text"]

    return None


root_agent = Agent(
    name="root_agent",
    model=resolve_model_with_fallback(),
    instruction=lambda _ctx: get_prompt("root"),
    sub_agents=[matching_agent, safety_agent, booking_agent],
    before_model_callback=before_model_callback,
)
