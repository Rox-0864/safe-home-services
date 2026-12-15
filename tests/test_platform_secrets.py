import os

import streamlit

from hogar_confianza.platform_secrets import load_platform_secrets


class FakeSecrets:
    def __init__(self, data):
        self._data = data

    def to_dict(self):
        return self._data


def test_load_platform_secrets_exports_scalars(monkeypatch):
    monkeypatch.delenv("PEY_API_KEY", raising=False)
    monkeypatch.setattr(streamlit, "secrets", FakeSecrets({"PEY_API_KEY": "abc", "N": 5}))
    exported = load_platform_secrets()
    assert exported == {"PEY_API_KEY": "abc", "N": "5"}
    assert os.environ["PEY_API_KEY"] == "abc"


def test_load_platform_secrets_does_not_override(monkeypatch):
    monkeypatch.setenv("PEY_API_KEY", "real")
    monkeypatch.setattr(streamlit, "secrets", FakeSecrets({"PEY_API_KEY": "otra"}))
    exported = load_platform_secrets()
    assert exported == {}
    assert os.environ["PEY_API_KEY"] == "real"


def test_load_platform_secrets_without_secrets_file(monkeypatch):
    class Boom:
        def to_dict(self):
            raise RuntimeError("no secrets")

    monkeypatch.setattr(streamlit, "secrets", Boom())
    assert load_platform_secrets() == {}
