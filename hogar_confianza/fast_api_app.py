import base64
import hashlib
import json
import logging

from dotenv import load_dotenv
from fastapi import FastAPI, Request

from hogar_confianza.platform_secrets import load_platform_secrets

load_platform_secrets()

from google.adk import Runner  # noqa: E402
from google.genai.types import Content, Part  # noqa: E402

from hogar_confianza.agent import root_agent  # noqa: E402
from hogar_confianza.database.engine import get_engine, init_db, set_db_engine  # noqa: E402
from hogar_confianza.database.seed import seed_providers  # noqa: E402
from hogar_confianza.payments.router import router as payments_router  # noqa: E402
from hogar_confianza.sessions import get_session_service  # noqa: E402

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

engine = get_engine()
init_db(engine)
seed_providers(engine)
set_db_engine(engine)

app = FastAPI(title="HogarConfianza API", version="1.0.0")
app.include_router(payments_router)


def _session_id_for(sub_name: str, payload: dict) -> str:
    """Session id determinístico a partir del payload (estable entre restarts)."""
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:8]
    return f"pubsub-{sub_name}-{digest}"

session_service = get_session_service()

runner = Runner(
    app_name="hogar-confianza",
    agent=root_agent,
    session_service=session_service,
)


@app.get("/health")
async def health():
    return {"status": "ok", "app": "hogar-confianza"}


@app.post("/chat")
async def chat(request: Request):
    body = await request.json()
    user_id = body.get("user_id", "anonymous")
    session_id = body.get("session_id", "default")
    message = body.get("message", "")

    try:
        await session_service.create_session(
            app_name="hogar-confianza",
            user_id=user_id,
            session_id=session_id,
        )
    except Exception:
        pass

    user_msg = Content(parts=[Part(text=message)], role="user")

    responses = []
    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=user_msg,
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    responses.append(part.text)

    return {"response": " ".join(responses)}


@app.post("/trigger/pubsub")
async def trigger_pubsub(request: Request):
    body = await request.json()
    subscription = body.get("subscription", "unknown")

    sub_name = subscription.split("/")[-1] if "/" in subscription else subscription

    message_data = body.get("message", {}).get("data", "")
    try:
        decoded = base64.b64decode(message_data).decode("utf-8")
        payload = json.loads(decoded)
    except Exception:
        payload = {"raw": message_data}

    session_id = _session_id_for(sub_name, payload)

    try:
        await session_service.create_session(
            app_name="hogar-confianza",
            user_id=sub_name,
            session_id=session_id,
        )
    except Exception:
        pass

    user_msg = Content(parts=[Part(text=json.dumps(payload, ensure_ascii=False))], role="user")

    responses = []
    async for event in runner.run_async(
        user_id=sub_name,
        session_id=session_id,
        new_message=user_msg,
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    responses.append(part.text)

    return {"session_id": session_id, "response": " ".join(responses)}
