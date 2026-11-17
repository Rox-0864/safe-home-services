import logging

from google.adk.sessions import DatabaseSessionService, InMemorySessionService

from hogar_confianza.database.engine import get_engine_url

logger = logging.getLogger(__name__)


def _async_db_url() -> str:
    """Convierte la URL de BD (síncrona) a su variante asíncrona."""
    url = get_engine_url()
    if url.startswith("sqlite"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if url.startswith("postgresql"):
        for driver in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgresql://"):
            if url.startswith(driver):
                return url.replace(driver, "postgresql+asyncpg://", 1)
    return url


def get_session_service():
    """Session service persistente (SQLite local / Postgres en producción).

    Cae a InMemorySessionService si el persistent store no está disponible.
    """
    try:
        return DatabaseSessionService(db_url=_async_db_url())
    except Exception as exc:
        logger.warning(
            "Session service persistente no disponible (%s). Usando in-memory.", exc
        )
        return InMemorySessionService()
