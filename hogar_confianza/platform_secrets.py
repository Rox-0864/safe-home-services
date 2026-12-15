"""Puente entre los Secrets de Streamlit Cloud y las variables de entorno.

En Streamlit Community Cloud las credenciales se configuran en *Advanced settings*
y se leen con ``st.secrets``; no hay archivo ``.env``. El resto de la aplicación
(``PeyConfig.from_env``, ``_model.resolve_model``) lee ``os.environ``, así que
copiamos los secrets de primer nivel a variables de entorno antes de importar los
módulos que las consumen.

Localmente no hace nada si no existe ``.streamlit/secrets.toml``.
"""

from __future__ import annotations

import os


def load_platform_secrets() -> dict[str, str]:
    """Copia ``st.secrets`` a ``os.environ`` sin sobrescribir lo ya definido.

    Devuelve las claves efectivamente exportadas (para debug/tests).
    """
    try:
        import streamlit as st

        secrets = st.secrets.to_dict()
    except Exception:
        return {}

    exported: dict[str, str] = {}
    for key, value in secrets.items():
        if not isinstance(key, str) or key in os.environ:
            continue
        if isinstance(value, bool):
            value = str(value).lower()
        if isinstance(value, (str, int, float)):
            os.environ[key] = str(value)
            exported[key] = str(value)
    return exported
