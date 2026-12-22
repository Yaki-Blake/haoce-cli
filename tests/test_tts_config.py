# -*- coding: utf-8 -*-
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import secret_store
import tts_config


def _cfg(**kw):
    cfg = {"provider": "magpie", "tts_backend": "qwen"}
    cfg.update(kw)
    return cfg


@pytest.fixture
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    for name in ("DASHSCOPE_API_KEY", "MINIMAX_API_KEY", "TTS_API_KEY", "CUSTOM_TTS_KEY"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def test_local_needs_no_key(isolated_store, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-env")
    key, source = tts_config.resolve_tts_key(_cfg())
    assert key == ""
    assert "本地" in source


def test_env_override_beats_preset_env(isolated_store, monkeypatch):
    monkeypatch.setenv("CUSTOM_TTS_KEY", "sk-override")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-preset")
    key, source = tts_config.resolve_tts_key(
        _cfg(tts_provider="dashscope", tts_api_key_env="CUSTOM_TTS_KEY"))
    assert key == "sk-override"
    assert "CUSTOM_TTS_KEY" in source


def test_preset_env(isolated_store, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-preset")
    key, source = tts_config.resolve_tts_key(_cfg(tts_provider="dashscope"))
    assert key == "sk-preset"
    assert "DASHSCOPE_API_KEY" in source


def test_key_file(isolated_store, tmp_path):
    kf = tmp_path / "tts.key"
    kf.write_text("sk-file\n", encoding="utf-8")
    key, source = tts_config.resolve_tts_key(
        _cfg(tts_provider="dashscope", tts_api_key_file=str(kf)))
    assert key == "sk-file"
    assert "key 文件" in source


@pytest.mark.skipif(os.name != "nt", reason="DPAPI 只在 Windows 上可用")
def test_dpapi_store_and_reuse_llm_key(isolated_store, monkeypatch):
    secret_store.save_key("tts_minimax", "sk-tts-mini")
    key, source = tts_config.resolve_tts_key(_cfg(tts_provider="minimax"))
    assert key == "sk-tts-mini"
    assert source == "本机加密存储"

    secret_store.save_key("dashscope", "sk-llm-dash")
    key, source = tts_config.resolve_tts_key(_cfg(tts_provider="dashscope"))
    assert key == "sk-llm-dash"
    assert source == "本机加密存储"


def test_credentials_refs_fallback(isolated_store, tmp_path):
    cred = tmp_path / "cred.yaml"
    cred.write_text("refs:\n  MINIMAX_H3_API_KEY: sk-ref-mini\n", encoding="utf-8")
    key, source = tts_config.resolve_tts_key(
        _cfg(tts_provider="minimax", credentials_file=str(cred)))
    assert key == "sk-ref-mini"
    assert "refs.MINIMAX_H3_API_KEY" in source


@pytest.mark.skipif(os.name != "nt", reason="DPAPI 只在 Windows 上可用")
def test_interactive_saves_key_encrypted_not_plaintext(isolated_store, tmp_path, monkeypatch):
    cfg_path = tmp_path / "ai_config.json"
    cfg_path.write_text(json.dumps({"provider": "magpie", "tts_backend": "qwen"}), encoding="utf-8")
    answers = iter(["minimax", "1", "sk-secret-mini"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))

    cfg = tts_config.edit_tts_config_interactive(path=str(cfg_path))
    assert cfg["tts_provider"] == "minimax"
    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert saved["tts_provider"] == "minimax"
    assert "sk-secret-mini" not in cfg_path.read_text(encoding="utf-8")
    assert secret_store.load_key("tts_minimax") == "sk-secret-mini"

    desc = tts_config.describe_tts(saved)
    assert "sk-secret-mini" not in desc
    assert "本机加密存储" in desc