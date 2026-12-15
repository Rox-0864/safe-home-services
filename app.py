import asyncio
import base64
import json

import streamlit as st

from hogar_confianza.platform_secrets import load_platform_secrets

# Streamlit Cloud entrega credenciales vía st.secrets; exportarlas antes de
# importar agent/config, que leen os.environ al cargarse.
load_platform_secrets()

from google.adk import Runner  # noqa: E402
from google.genai.types import Content, Part  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from hogar_confianza.agent import root_agent  # noqa: E402
from hogar_confianza.database.engine import get_db_engine, get_engine, init_db, set_db_engine  # noqa: E402
from hogar_confianza.database.models import BookingDB, PaymentStatus, ProviderDB  # noqa: E402
from hogar_confianza.database.seed import seed_providers  # noqa: E402
from hogar_confianza.i18n import get_language, get_service_label, get_ui, set_language  # noqa: E402
from hogar_confianza.payments.client import PeyApiError  # noqa: E402
from hogar_confianza.payments.service import (  # noqa: E402
    PaymentNotConfigured,
    PaymentService,
    PaymentStateError,
)
from hogar_confianza.sessions import get_session_service  # noqa: E402
from hogar_confianza.tools.safety_tools import check_in_provider, check_out_provider, trigger_panic_button  # noqa: E402

POLL_INTERVAL_SECONDS = 5
POLL_MAX_ATTEMPTS = 72

st.set_page_config(page_title=get_ui("page_title"), page_icon="🏠", layout="wide")

USER_ID = "web-user-001"
SESSION_ID = "web-session-001"


@st.cache_resource
def init_app():
    engine = get_engine()
    init_db(engine)
    seed_providers(engine)
    set_db_engine(engine)

    session_service = get_session_service()
    runner = Runner(
        app_name="hogar-confianza",
        agent=root_agent,
        session_service=session_service,
    )
    return runner, session_service


def run_agent(message: str, runner, session_service) -> str:
    async def _run():
        try:
            await session_service.create_session(
                app_name="hogar-confianza",
                user_id=USER_ID,
                session_id=SESSION_ID,
            )
        except Exception:
            pass
        user_msg = Content(parts=[Part(text=message)], role="user")
        responses = []
        async for event in runner.run_async(
            user_id=USER_ID,
            session_id=SESSION_ID,
            new_message=user_msg,
        ):
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        responses.append(part.text)
        return " ".join(responses)

    return asyncio.run(_run())


def render_provider_cards(text: str):
    try:
        providers = json.loads(text)
        if not isinstance(providers, list) or not providers:
            return False
        if not isinstance(providers[0], dict) or "id" not in providers[0]:
            return False
        cols = st.columns(min(3, len(providers)))
        for i, p in enumerate(providers):
            with cols[i % 3]:
                verified = get_ui("verified")
                not_verified = get_ui("not_verified")
                badge = f"✅ {verified}" if p.get("verified") else f"⚠️ {not_verified}"
                has_ins = get_ui("with_insurance")
                no_ins = get_ui("without_insurance")
                insurance = f"🛡️ {has_ins}" if p.get("has_insurance") else f"❌ {no_ins}"
                st.markdown(f"**{p['name']}**")
                st.markdown(f"⭐ {p.get('rating', 'N/A')} | Trust: {p.get('trust_score', 'N/A')}")
                yrs = get_ui("years")
                jbs = get_ui("jobs")
                st.markdown(f"📅 {p.get('years_experience', 0)} {yrs} | {p.get('completed_jobs', 0)} {jbs}")
                st.markdown(f"{badge} | {insurance}")
                if st.button(f"{get_ui('select')} {p['name']}", key=f"sel_{p['id']}"):
                    st.session_state.selected_provider = p
                    st.rerun()
        return True
    except (json.JSONDecodeError, TypeError):
        return False


def render_booking_info(text: str):
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            return False
        if "booking_id" in data:
            st.success(f"📋 {get_ui('bookings_title')} {data['booking_id']}")
            st.markdown(f"**{get_ui('status')}**: {data.get('status', 'N/A')}")
            amount = data.get("amount", data.get("amount_held"))
            if amount is not None:
                st.markdown(f"**{get_ui('amount')}**: ${amount:,.2f} MXN")
            if "message" in data:
                st.info(data["message"])
            return True
    except (json.JSONDecodeError, TypeError):
        return False


def parse_and_render(text: str):
    if render_provider_cards(text):
        return
    if render_booking_info(text):
        return
    st.markdown(text)


def get_user_bookings() -> list:
    engine = get_db_engine()
    with Session(engine) as session:
        stmt = select(BookingDB)
        bookings = session.exec(stmt).all()
        return bookings


def _payment_service() -> PaymentService:
    return PaymentService()


def _sync_payment(booking_id: str) -> None:
    try:
        view = _payment_service().sync_charge(booking_id)
    except (PaymentNotConfigured, PaymentStateError, PeyApiError) as exc:
        st.error(f"{get_ui('payment_error')}: {exc}")
        return
    except Exception as exc:  # noqa: BLE001 - la UI no debe romperse por un fallo de red
        st.error(f"{get_ui('payment_error')}: {exc}")
        return
    if view.paid:
        st.success(f"✅ {get_ui('payment_paid')}")
        st.rerun()


def _create_payment(booking_id: str) -> None:
    try:
        _payment_service().create_charge(booking_id)
    except PaymentNotConfigured:
        st.warning(get_ui("payment_not_configured"))
        return
    except (PaymentStateError, PeyApiError) as exc:
        st.error(f"{get_ui('payment_error')}: {exc}")
        return
    st.rerun()


@st.fragment(run_every=POLL_INTERVAL_SECONDS)
def payment_poll_fragment(booking_id: str) -> None:
    key = f"poll_{booking_id}"
    attempts = int(st.session_state.get(key, 0))
    if attempts >= POLL_MAX_ATTEMPTS:
        return
    st.session_state[key] = attempts + 1
    try:
        view = _payment_service().sync_charge(booking_id)
    except Exception:  # noqa: BLE001 - polling silencioso, el botón manual reporta el error
        return
    if view.paid:
        st.success(f"✅ {get_ui('payment_paid')}")
        st.rerun(scope="app")


def render_payment_section(booking: BookingDB) -> None:
    st.markdown(f"**{get_ui('payment_section')}**")
    try:
        view = _payment_service().get_payment(booking.id)
    except Exception as exc:  # noqa: BLE001
        st.caption(f"{get_ui('payment_error')}: {exc}")
        return

    if view is None or view.status is None:
        if st.button(get_ui("generate_qr"), key=f"gen_{booking.id}", use_container_width=True):
            _create_payment(booking.id)
        return

    if view.status == PaymentStatus.PAGADO:
        st.success(f"✅ {get_ui('payment_paid')}")
        if view.transaction_id:
            st.caption(f"{get_ui('payment_tx')}: {view.transaction_id}")
        return

    if view.status == PaymentStatus.EXPIRADO:
        st.warning(get_ui("payment_expired"))
        if st.button(get_ui("generate_qr"), key=f"regen_{booking.id}", use_container_width=True):
            _create_payment(booking.id)
        return

    if view.status == PaymentStatus.CANCELADO:
        st.caption(f"{get_ui('status')}: {view.status}")
        return

    if view.qr_image_b64:
        try:
            st.image(base64.b64decode(view.qr_image_b64), width=230)
        except (ValueError, TypeError):
            st.code(view.qr_string or "", language=None)
    elif view.qr_string:
        st.code(view.qr_string, language=None)

    st.caption(f"{get_ui('payment_scan')} · ${view.amount:,.2f} MXN")
    st.caption(get_ui("payment_poll_caption"))
    payment_poll_fragment(booking.id)

    if st.button(get_ui("check_payment"), key=f"chk_{booking.id}", use_container_width=True):
        _sync_payment(booking.id)


def sidebar_ui():
    with st.sidebar:
        st.title("🏠 HogarConfianza")

        lang = get_language()
        cols = st.columns([1, 1])
        with cols[0]:
            if st.button("🇪🇸 ES", type="primary" if lang == "es" else "secondary", use_container_width=True):
                set_language("es")
                st.session_state.language = "es"
                st.rerun()
        with cols[1]:
            if st.button("🇬🇧 EN", type="primary" if lang == "en" else "secondary", use_container_width=True):
                set_language("en")
                st.session_state.language = "en"
                st.rerun()

        st.divider()

        if "user_name" not in st.session_state:
            st.subheader(get_ui("register_title"))
            name = st.text_input(get_ui("name_label"), key="reg_name")
            phone = st.text_input(get_ui("phone_label"), key="reg_phone")
            if st.button(get_ui("register_button")) and name and phone:
                st.session_state.user_name = name
                st.session_state.user_phone = phone
                st.rerun()
        else:
            st.success(f"👤 {st.session_state.user_name}")
            st.caption(f"📱 {st.session_state.user_phone}")

        st.divider()
        st.subheader(f"📋 {get_ui('bookings_title')}")

        bookings = get_user_bookings()
        if not bookings:
            st.caption(get_ui("no_bookings"))
        else:
            for b in bookings:
                status_icon = {
                    get_ui("booking_status_pending"): "⏳",
                    get_ui("booking_status_approved"): "⏳",
                    get_ui("booking_status_confirmed"): "✅",
                    get_ui("booking_status_completed"): "✔️",
                    get_ui("booking_status_rejected"): "❌",
                    get_ui("booking_status_held"): "🔄",
                }.get(b.status, "❓")
                with st.expander(f"{status_icon} {b.service} - {b.id}"):
                    st.markdown(f"**{get_ui('status')}**: {b.status}")
                    st.markdown(f"**{get_ui('provider')}**: {b.provider_id}")
                    st.markdown(f"**{get_ui('date')}**: {b.scheduled_date} {b.scheduled_time}")
                    st.markdown(f"**{get_ui('amount')}**: ${b.amount:,.2f} MXN")
                    render_payment_section(b)
                    if b.status == get_ui("booking_status_confirmed"):
                        if st.button(f"🔐 {get_ui('check_in')}", key=f"ci_{b.id}"):
                            result = json.loads(check_in_provider(b.id, b.provider_id, "Domicilio"))
                            st.success(result.get("message", "Check-in realizado"))
                        if st.button(f"🔓 {get_ui('check_out')}", key=f"co_{b.id}"):
                            result = json.loads(check_out_provider(b.id, b.provider_id, 2.0))
                            st.success(result.get("message", "Check-out realizado"))

        st.divider()
        if bookings:
            if st.button(f"🚨 {get_ui('panic_button')}", type="primary", use_container_width=True):
                for b in bookings:
                    if b.status == get_ui("booking_status_confirmed"):
                        result = json.loads(trigger_panic_button(b.id, "Domicilio"))
                        st.error(result.get("message", "🚨 ALERTA DE EMERGENCIA"))
                        break


_SERVICE_ORDER = [
    "plomeria",
    "electricidad",
    "limpieza",
    "pintura",
    "cerrajeria",
    "carpinteria",
    "jardineria",
    "albañileria",
    "impermeabilizacion",
]


def available_services() -> list[str]:
    with Session(get_db_engine()) as session:
        found = set(session.exec(select(ProviderDB.service).distinct()).all())
    ordered = [s for s in _SERVICE_ORDER if s in found]
    return ordered + sorted(found - set(ordered))


def send_prompt(prompt: str, runner, session_service) -> None:
    """Agrega el mensaje del usuario, corre el agente y re-renderiza."""
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner(get_ui("spinner")):
            response = run_agent(prompt, runner, session_service)
        parse_and_render(response)
    st.session_state.messages.append({"role": "assistant", "content": response})
    st.rerun()


def main():
    lang = st.query_params.get("lang", st.session_state.get("language", "es"))
    st.session_state.language = lang
    set_language(lang)

    runner, session_service = init_app()

    if "messages" not in st.session_state:
        st.session_state.messages = [{"role": "assistant", "content": get_ui("welcome")}]

    sidebar_ui()

    chat_col, _ = st.columns([3, 1])

    with chat_col:
        st.title(f"💬 {get_ui('app_title')}")

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                if msg["role"] == "assistant":
                    parse_and_render(msg["content"])
                else:
                    st.markdown(msg["content"])

        if len(st.session_state.messages) <= 1:
            st.caption(get_ui("quick_hint"))
            services = available_services()
            for start in range(0, len(services), 4):
                cols = st.columns(4)
                for col, service in zip(cols, services[start:start + 4]):
                    with col:
                        if st.button(
                            get_service_label(service),
                            key=f"svc_{service}",
                            use_container_width=True,
                        ):
                            send_prompt(f"Necesito un servicio de {service}", runner, session_service)

        if prompt := st.chat_input(get_ui("chat_input")):
            send_prompt(prompt, runner, session_service)


if __name__ == "__main__":
    main()
