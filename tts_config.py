# -*- coding: utf-8 -*-
"""语音合成（TTS）接口配置：供应商 / API key。

朗读默认走本地 Qwen3-TTS，不需要 key；如果改用在线语音合成
（阿里云百炼 CosyVoice / Qwen-TTS、MiniMax、硅基流动、OpenAI 等），
在这里单独配置 TTS 的 key。key 用 Windows DPAPI 加密存本机，
不写进 ai_config.json，也不进项目目录。

key 查找顺序（与 ai_client.resolve_key 一致）：
    显式环境变量（tts_api_key_env）-> 供应商默认环境变量 -> key 文件
    -> 本机加密存储（菜单 9 写入）-> DSH 凭据文件 refs。
"""
from __future__ import annotations

import os

from ai_client import (
    CONFIG_FILE, DEFAULT_CONFIG, _ask, _read_credential_refs, _read_secret,
    load_config, save_config,
)

# 语音合成供应商预设：api_key_env 是默认环境变量名，ref 是 DSH 凭据里的名字。
TTS_PROVIDERS = {
    "local": {
        "hint": "本地 Qwen3-TTS（当前默认，不需要 key）",
        "api_key_env": "",
        "ref": "",
    },
    "dashscope": {
        "hint": "阿里云百炼 CosyVoice / Qwen-TTS",
        "api_key_env": "DASHSCOPE_API_KEY",
        "ref": "DASHSCOPE_API_KEY",
    },
    "minimax": {
        "hint": "MiniMax 语音合成（海螺）",
        "api_key_env": "MINIMAX_API_KEY",
        "ref": "MINIMAX_H3_API_KEY",
    },
    "modelscope": {
        "hint": "魔搭 ModelScope（Qwen3-TTS / CosyVoice）",
        "api_key_env": "MODELSCOPE_API_KEY",
        "ref": "MODELSCOPE_API_KEY",
    },
    "siliconflow": {
        "hint": "硅基流动 SiliconFlow（CosyVoice2）",
        "api_key_env": "SILICONFLOW_API_KEY",
        "ref": "SILICONFLOW_API_KEY",
    },
    "openai": {
        "hint": "OpenAI TTS（gpt-4o-mini-tts）",
        "api_key_env": "OPENAI_API_KEY",
        "ref": "OPENAI_API_KEY",
    },
    "custom": {
        "hint": "自定义 TTS 服务（Bearer key）",
        "api_key_env": "TTS_API_KEY",
        "ref": "",
    },
}


def tts_provider(cfg: dict) -> str:
    """当前 TTS 供应商；没配过就按朗读后端推断（默认本地，不需要 key）。"""
    name = (cfg.get("tts_provider") or "").strip().lower()
    if name:
        return name
    backend = (cfg.get("tts_backend") or "qwen").strip().lower()
    if backend in ("qwen", "cosyvoice", "edge", "local"):
        return "local"
    return backend


def _secret_names(provider: str) -> list:
    """本机加密存储里可能的名字：专用名优先，其次复用菜单 8 存过的同名 key。"""
    names = [f"tts_{provider}"]
    if provider and provider != "local":
        names.append(provider)
    return names


def resolve_tts_key(cfg: dict | None = None):
    """按顺序找语音合成 key，返回 (key, 来源说明)；找不到返回 ("", "")。"""
    cfg = cfg if cfg is not None else load_config()
    provider = tts_provider(cfg)
    if provider == "local":
        return "", "本地服务（不需要 key）"
    preset = TTS_PROVIDERS.get(provider, {})

    env_names = []
    override = (cfg.get("tts_api_key_env") or "").strip()
    if override:
        env_names.append(override)
    if preset.get("api_key_env"):
        env_names.append(preset["api_key_env"])
    if not env_names:
        env_names.append(f"{provider.upper()}_API_KEY")
    for env_name in env_names:
        val = (os.environ.get(env_name) or "").strip()
        if val:
            return val, f"环境变量 {env_name}"

    key_file = (cfg.get("tts_api_key_file") or "").strip()
    if key_file and os.path.exists(key_file):
        try:
            with open(key_file, "r", encoding="utf-8") as f:
                val = f.read().strip()
            if val:
                return val, f"key 文件 {key_file}"
        except Exception:
            pass

    try:
        from secret_store import load_key
        for name in _secret_names(provider):
            val = load_key(name)
            if val:
                return val, "本机加密存储"
    except Exception:
        pass

    ref_name = preset.get("ref") or ""
    if ref_name:
        cred_file = cfg.get("credentials_file") or DEFAULT_CONFIG.get("credentials_file")
        refs = _read_credential_refs(cred_file or "")
        val = (refs.get(ref_name) or "").strip()
        if val:
            return val, f"本机凭据 refs.{ref_name}"
    return "", ""


def describe_tts(cfg: dict | None = None) -> str:
    """一句话描述当前语音合成配置（不含 key 明文）。"""
    cfg = cfg if cfg is not None else load_config()
    provider = tts_provider(cfg)
    backend = (cfg.get("tts_backend") or "qwen").strip().lower()
    url = cfg.get("cosyvoice_url") or "http://127.0.0.1:8001/tts"
    key, source = resolve_tts_key(cfg)
    if provider == "local":
        key_state = "不需要 key"
    elif key:
        key_state = f"已找到（{source}）"
    else:
        key_state = "未设置"
    return (f"朗读后端 {backend} | TTS 供应商 {provider} | 地址 {url} | "
            f"key {key_state}")


def edit_tts_config_interactive(cfg: dict | None = None, path: str = CONFIG_FILE) -> dict:
    """交互式设置语音合成供应商和 API key。key 用 DPAPI 加密存本机，不进项目文件。"""
    cfg = dict(cfg or load_config(path))
    from pretty import section, table

    print(section("设置语音合成接口（TTS API key）"))
    rows = [[name, preset.get("api_key_env") or "—", preset.get("hint", "")]
            for name, preset in TTS_PROVIDERS.items()]
    print(table(["供应商", "默认环境变量", "说明"], rows))
    print(f"当前：{describe_tts(cfg)}")

    cur = tts_provider(cfg)
    name = _ask(f"用哪个语音合成供应商？（当前 {cur}）", cur, show_default=False).strip().lower()
    if name not in TTS_PROVIDERS:
        print(f"没这个供应商：{name}。可选：{', '.join(TTS_PROVIDERS)}")
        return cfg
    preset = TTS_PROVIDERS[name]
    cfg["tts_provider"] = name

    if name == "custom":
        env_name = _ask("key 的环境变量名", (cfg.get("tts_api_key_env") or preset["api_key_env"]))
        cfg["tts_api_key_env"] = env_name or None
    elif name != "local":
        cfg["tts_api_key_env"] = None

    if name == "local":
        print("本地 Qwen3-TTS 不需要 API key。")
    else:
        hint = cfg.get("tts_api_key_env") or preset.get("api_key_env") or f"{name.upper()}_API_KEY"
        have = ""
        try:
            from secret_store import load_key
            for secret_name in _secret_names(name):
                have = load_key(secret_name)
                if have:
                    break
        except Exception:
            pass
        print(f"\nAPI key（{hint}）：当前 {'已保存（加密）' if have else '没设置'}")
        print("  1) 输入新的 key —— 用 Windows 加密存到本机（不写进项目文件）")
        print("  2) 跳过 —— 用环境变量 / key 文件 / 本机凭据里的")
        print("  3) 删除本机已存的 key")
        act = _ask("选哪个？（回车 = 2）", "2")
        if act == "1":
            key = _read_secret(f"粘贴 {hint}（输入不显示）: ")
            if key:
                from secret_store import save_key
                p = save_key(f"tts_{name}", key)
                print(f"已加密保存到：{p}")
            else:
                print("没输入内容，key 未修改。")
        elif act == "3":
            try:
                from secret_store import delete_key
                print("已删除。" if delete_key(f"tts_{name}") else "本机没有存这个 key。")
            except Exception as e:
                print(f"删除失败：{e}")

    save_config(cfg, path)
    print(f"\n配置已写入 {os.path.basename(path)}（不含 key 明文）。")
    print(f"当前：{describe_tts(cfg)}")
    return cfg