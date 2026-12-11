from __future__ import annotations

import logging
import sys
import types
from types import SimpleNamespace

import pytest
from pydantic_ai import Agent
from pydantic_ai.embeddings import Embedder

from app.remediation import tracing


def _settings(**over):
    base = {
        "langfuse": True,
        "langfuse_public_key": "pk",
        "langfuse_secret_key": "sk",
        "langfuse_host": "https://lf.example.com",
        "langfuse_record_content": False,
    }
    return SimpleNamespace(**{**base, **over})


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(tracing, "_done", False)
    monkeypatch.delitem(sys.modules, "langfuse", raising=False)
    monkeypatch.setattr(Agent, "instrument_all", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(Embedder, "instrument_all", staticmethod(lambda *a, **k: None))


def _use(monkeypatch, settings):
    monkeypatch.setattr(tracing, "get_settings", lambda: settings)


def _fake_langfuse(monkeypatch, cls):
    mod = types.ModuleType("langfuse")
    mod.Langfuse = cls
    monkeypatch.setitem(sys.modules, "langfuse", mod)


def test_flag_off_does_not_import_langfuse_or_instrument(monkeypatch):
    calls = []
    monkeypatch.setattr(Agent, "instrument_all", staticmethod(calls.append))
    _use(monkeypatch, _settings(langfuse=False))
    tracing.setup_tracing()
    assert "langfuse" not in sys.modules
    assert calls == []


def test_missing_key_warns_and_creates_no_client(monkeypatch, caplog):
    created = []
    _fake_langfuse(monkeypatch, lambda **k: created.append(k))
    _use(monkeypatch, _settings(langfuse_secret_key=""))
    with caplog.at_level(logging.INFO, logger=tracing.logger.name):
        tracing.setup_tracing()
    assert created == []
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "LANGFUSE_SECRET_KEY" in warnings[0].getMessage()


@pytest.mark.parametrize("record", [False, True])
def test_enabled_creates_client_and_instruments(monkeypatch, caplog, record):
    created, agent_calls, embedder_calls = [], [], []
    _fake_langfuse(monkeypatch, lambda **k: created.append(k))
    monkeypatch.setattr(Agent, "instrument_all", staticmethod(agent_calls.append))
    monkeypatch.setattr(Embedder, "instrument_all", staticmethod(embedder_calls.append))
    _use(monkeypatch, _settings(langfuse_record_content=record))
    with caplog.at_level(logging.INFO, logger=tracing.logger.name):
        tracing.setup_tracing()
    assert created == [
        {"public_key": "pk", "secret_key": "sk", "base_url": "https://lf.example.com"}
    ]
    assert len(agent_calls) == len(embedder_calls) == 1
    assert agent_calls[0] is embedder_calls[0]
    assert agent_calls[0].include_content is record
    assert "https://lf.example.com" in caplog.text


def test_no_host_warns_about_cloud(monkeypatch, caplog):
    created = []
    _fake_langfuse(monkeypatch, lambda **k: created.append(k))
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    _use(monkeypatch, _settings(langfuse_host=""))
    with caplog.at_level(logging.INFO, logger=tracing.logger.name):
        tracing.setup_tracing()
    assert created[0]["base_url"] == "https://cloud.langfuse.com"
    assert [r.levelno for r in caplog.records if r.name == tracing.logger.name] == [logging.WARNING]
    assert "https://cloud.langfuse.com" in caplog.text


def test_second_call_does_nothing(monkeypatch):
    created = []
    _fake_langfuse(monkeypatch, lambda **k: created.append(k))
    _use(monkeypatch, _settings())
    tracing.setup_tracing()
    tracing.setup_tracing()
    assert len(created) == 1


def test_base_url_env_is_passed_and_logged_without_warning(monkeypatch, caplog):
    created = []
    _fake_langfuse(monkeypatch, lambda **k: created.append(k))
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://env.example.com")
    _use(monkeypatch, _settings(langfuse_host=""))
    with caplog.at_level(logging.INFO, logger=tracing.logger.name):
        tracing.setup_tracing()
    assert created[0]["base_url"] == "https://env.example.com"
    assert [r.levelno for r in caplog.records if r.name == tracing.logger.name] == [logging.INFO]
