# -*- coding: utf-8 -*-
"""LLM 客户端：OpenAI 兼容 /chat/completions + Ollama。

约束：
- API key 只从环境变量（或外部 key 文件）读，不写进本目录文件、不打印明文。
- 供应商 / 模型 / 端点全部落在 ai_config.json，换模型不用改代码。
- 只做文本生成，不做任何平台写入；写入由 ai_task.py 统一控制（默认 dry-run）。
"""
from __future__ import annotations

import asyncio
import getpass
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "ai_config.json")

# 供应商预设：base + path 拼成完整 chat completions 地址
PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "path": "/chat/completions",
        "api_key_env": "DEEPSEEK_API_KEY",
        "model": "deepseek-chat",
    },
    "siliconflow": {
        "base_url": "https://api.siliconflow.cn/v1",
        "path": "/chat/completions",
        "api_key_env": "SILICONFLOW_API_KEY",
        "model": "Qwen/Qwen2.5-7B-Instruct",
    },
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "path": "/chat/completions",
        "api_key_env": "DASHSCOPE_API_KEY",
        "model": "qwen-plus",
    },
    "moonshot": {
        "base_url": "https://api.moonshot.cn/v1",
        "path": "/chat/completions",
        "api_key_env": "MOONSHOT_API_KEY",
        "model": "moonshot-v1-8k",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "path": "/chat/completions",
        "api_key_env": "OPENAI_API_KEY",
        "model": "gpt-4o-mini",
    },
    "zhipu": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "path": "/chat/completions",
        "api_key_env": "ZHIPU_API_KEY",
        "model": "glm-4.5-flash",
    },
    "ollama": {
        "base_url": "http://127.0.0.1:11434/v1",
        "path": "/chat/completions",
        "api_key_env": "",           # 本地无需 key
        "model": "qwen2.5:7b",
    },
    "magpie": {
        # DSH profile 里 magpie 的 openai-completions 路由，key 走 DSH refs。
        "base_url": "http://127.0.0.1:3425/v1",
        "path": "/chat/completions",
        "api_key_env": "MAGPIE_GATEWAY_KEY",
        "model": "group/group-4",
    },
}

# Magpie 路由组：用户在菜单里只在这两个之间选。
MAGPIE_ROUTES = {
    "daily": ("group/group-4", "每日更新 · routing group"),
    "dalit": ("group/group", "达利特 · routing group"),
}

DEFAULT_CONFIG = {
    "provider": "zhipu",
    "model": None,          # None = 用供应商默认
    "base_url": None,       # None = 用供应商默认；填了就覆盖（可接中转/自建网关）
    "path": None,           # None = 用供应商默认，一般是 /chat/completions
    "temperature": 0.85,
    "max_tokens": 4096,
    "timeout": 180,
    "retry": 3,
    "retry_wait": 5,
    # 可选的凭据文件（如 DSH 的 refs 里存着各家的 key），只读、不复制、不落盘。
    # 默认留空：需要时在 ai_config.json 里填自己的路径。
    "credentials_file": None,
}

# 供应商的中文说明（菜单里给人看）
PROVIDER_HINT = {
    "deepseek": "DeepSeek 官方（便宜，需充值）",
    "siliconflow": "硅基流动 SiliconFlow（聚合多家模型）",
    "dashscope": "阿里云百炼 DashScope（qwen 系列）",
    "moonshot": "月之暗面 Moonshot（kimi 系列）",
    "openai": "OpenAI 官方（gpt 系列，国内直连常超时）",
    "zhipu": "智谱 GLM（glm-4.5-flash 免费档可用）",
    "ollama": "本机 Ollama（离线，不需要 key）",
    "magpie": "Magpie 本地网关（复用 DSH 凭据；每日更新 / 达利特）",
    "custom": "自定义地址（自己填 URL，比如中转站或自建网关）",
}

# DSH 凭据文件里可复用的 key 名（refs.<NAME>）
CREDENTIAL_REF_NAMES = {
    "zhipu": "ZHIPU_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "shusheng": "SHUSHENG_API_KEY",
    "minimax": "MINIMAX_H3_API_KEY",
    "magpie": "MAGPIE_GATEWAY_KEY",
}


class LLMError(Exception):
    pass


class LLMKeyMissing(LLMError):
    pass


def load_config(path: str = CONFIG_FILE) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                user = json.load(f)
            if isinstance(user, dict):
                cfg.update(user)
        except Exception as e:  # 配置坏了不要拖垮脚本
            print(f"[warn] ai_config.json 读取失败，用默认值：{e!r}")
    return cfg


def save_config(cfg: dict, path: str = CONFIG_FILE) -> None:
    """写配置（只写非敏感字段；api_key 永远不落盘）。"""
    safe = {k: v for k, v in cfg.items() if k not in ("api_key",)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(safe, f, ensure_ascii=False, indent=2)


def apply_provider(cfg: dict, provider: str, model: str | None = None) -> dict:
    """切换供应商：清掉上一家专属的地址/路径/模型，避免新供应商串到旧端点。

    只清"仍是上一家默认值"的字段；用户自己填的自定义地址会保留。
    """
    old_provider = (cfg.get("provider") or "").lower()
    new_provider = (provider or "").lower()
    if old_provider and old_provider != new_provider:
        old = PROVIDERS.get(old_provider, {})
        for key in ("base_url", "path", "model"):
            if cfg.get(key) == old.get(key):
                cfg[key] = None
    cfg["provider"] = new_provider
    if model is not None:
        cfg["model"] = model or None
    return cfg


def _read_credential_refs(path: str) -> dict:
    """从 DSH 凭据文件里读 refs.<NAME>（只读，不复制、不打印明文）。

    优先用 PyYAML；没有就退回正则（只认顶层 refs 下的标量行）。
    """
    if not path or not os.path.exists(path):
        return {}
    try:
        import yaml  # type: ignore
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if isinstance(data, dict):
            refs = data.get("refs")
            if isinstance(refs, dict):
                return {str(k): str(v).strip() for k, v in refs.items()
                        if isinstance(v, (str, int, float))}
    except Exception:
        pass
    # 退回：抓 "  NAME: value" 这种顶层两空格缩进的标量
    out = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            in_refs = False
            for line in f:
                if re.match(r"^refs\s*:\s*$", line):
                    in_refs = True
                    continue
                if in_refs:
                    if re.match(r"^\S", line):      # 出了 refs 段
                        break
                    m = re.match(r"^\s+([A-Za-z0-9_]+)\s*:\s*['\"]?([^\s'\"]+)", line)
                    if m:
                        out[m.group(1)] = m.group(2)
    except Exception:
        return {}
    return out


def resolve_key(cfg: dict) -> str:
    """按顺序找 key：显式环境变量名 -> 供应商默认环境变量 -> 外部 key 文件
    -> 本机加密凭据（DPAPI）-> DSH 凭据文件 refs。
    """
    provider = (cfg.get("provider") or "deepseek").lower()
    preset = PROVIDERS.get(provider, {})
    env_names = []
    if cfg.get("api_key_env"):
        env_names.append(cfg["api_key_env"])
    if preset.get("api_key_env"):
        env_names.append(preset["api_key_env"])
    env_names.append(f"{provider.upper()}_API_KEY")
    for name in env_names:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    key_file = cfg.get("api_key_file")
    if key_file and os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            val = f.read().strip()
        if val:
            return val
    # 本机 DPAPI 加密存储（菜单里「设置 API key」写进去的）
    try:
        from secret_store import load_key
        val = load_key(provider)
        if val:
            return val
    except Exception:
        pass
    # 本机 DSH 凭据文件（refs 里存着各家的 key）
    cred_name = CREDENTIAL_REF_NAMES.get(provider)
    if cred_name:
        refs = _read_credential_refs(cfg.get("credentials_file") or DEFAULT_CONFIG["credentials_file"])
        val = (refs.get(cred_name) or "").strip()
        if val:
            return val
    if provider == "ollama":
        return "ollama-local"      # 本地服务不校验
    raise LLMKeyMissing(
        "没找到 API key。任选一种：\n"
        f"  1) 菜单里选「设置 API key / 地址」（推荐，key 用 Windows 加密存本机）\n"
        f"  2) 在 PowerShell 里设环境变量：$env:{env_names[0]}=\"sk-xxx\"（当前会话有效）\n"
        f"  3) 或把 key 写进一个纯文本文件，在 ai_config.json 里设 \"api_key_file\": \"D:\\\\keys\\\\xx.txt\"\n"
        f"  已支持的供应商：{', '.join(PROVIDERS)}"
    )


def build_endpoint(cfg: dict) -> str:
    provider = (cfg.get("provider") or "deepseek").lower()
    preset = PROVIDERS.get(provider)
    if preset is None:
        base = (cfg.get("base_url") or "").rstrip("/")
        path = cfg.get("path") or "/chat/completions"
        if not base:
            raise LLMError(f"未知供应商 {provider}，且没给 base_url")
        return base + path
    base = (cfg.get("base_url") or preset["base_url"]).rstrip("/")
    path = cfg.get("path") or preset["path"]
    return base + path


def build_model(cfg: dict) -> str:
    provider = (cfg.get("provider") or "deepseek").lower()
    preset = PROVIDERS.get(provider, {})
    return cfg.get("model") or preset.get("model") or "gpt-4o-mini"


def _strip_fences(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _strip_markdown(text: str) -> str:
    """去掉平台不认的 markdown 记号（好策正文是富文本但不需要 *italic* / **bold**）。"""
    t = text or ""
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"\*(.+?)\*", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.M)
    return t.strip()


# 推理模型（thinking）会把 token 预算吃掉，导致 content 为空
THINKING_PROVIDERS = {"zhipu"}


class LLMClient:
    """异步 chat 客户端（OpenAI 兼容协议）。"""

    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or load_config()
        self.provider = (self.cfg.get("provider") or "deepseek").lower()
        self.api_key = resolve_key(self.cfg)
        self.endpoint = build_endpoint(self.cfg)
        self.model = build_model(self.cfg)
        self._session = None

    async def _get_session(self):
        if self._session is None or self._session.closed:
            import aiohttp
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=float(self.cfg.get("timeout", 180)))
            )
        return self._session

    async def close(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def chat(self, messages, temperature=None, max_tokens=None) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": float(self.cfg.get("temperature", 0.85) if temperature is None else temperature),
            "max_tokens": int(self.cfg.get("max_tokens", 4096) if max_tokens is None else max_tokens),
            "stream": False,
        }
        # 推理模型：默认关掉 thinking，否则思维链吃光 max_tokens、content 返回空
        if self.provider in THINKING_PROVIDERS and self.cfg.get("thinking", "disabled") == "disabled":
            payload["thinking"] = {"type": "disabled"}
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "ollama-local":
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_err = None
        for attempt in range(1, int(self.cfg.get("retry", 3)) + 1):
            try:
                session = await self._get_session()
                async with session.post(self.endpoint, json=payload, headers=headers) as resp:
                    body = await resp.text()
                    if resp.status == 200:
                        try:
                            data = json.loads(body)
                        except json.JSONDecodeError as e:
                            raise LLMError(f"返回不是 JSON：{body[:200]!r}") from e
                        try:
                            msg = data["choices"][0]["message"]
                        except (KeyError, IndexError, TypeError) as e:
                            raise LLMError(f"返回结构不对：{body[:300]!r}") from e
                        content = (msg.get("content") or "").strip()
                        reasoning = (msg.get("reasoning_content") or "").strip()
                        if not content:
                            # 推理模型预算不够时 content 空、思维链有货：换大预算重试
                            detail = f"（reasoning {len(reasoning)} 字符）" if reasoning else ""
                            raise LLMError(f"上游返回空内容{detail}")
                        return _strip_fences(_strip_markdown(content))
                    raise LLMError(_http_error_message(resp.status, body))
            except LLMKeyMissing:
                raise
            except Exception as e:
                last_err = e
                if "返回空内容" in str(e) and attempt < int(self.cfg.get("retry", 3)):
                    payload["max_tokens"] = min(int(payload["max_tokens"]) * 3, 16384)
                    payload.pop("thinking", None)   # 放开 thinking，让它把预算花在推理上
                    print(f"  [llm] 内容为空，放宽 max_tokens 到 {payload['max_tokens']} 重试")
                    await asyncio.sleep(1)
                    continue
                if attempt < int(self.cfg.get("retry", 3)):
                    wait = float(self.cfg.get("retry_wait", 5)) * attempt
                    print(f"  [llm] 第 {attempt} 次失败（{e}），{wait:.0f}s 后重试")
                    await asyncio.sleep(wait)
        raise LLMError(f"LLM 调用失败：{last_err!r}")


def _http_error_message(status: int, body: str) -> str:
    hint = {
        401: "key 无效或没带 Authorization 头",
        402: "账户余额不足（DeepSeek 会返回 402 Insufficient Balance），先去充值",
        403: "被拒：key 没权限 / 地域限制 / 模型没开通",
        404: "地址或模型名不对，检查 base_url 与 model",
        429: "触发限流或余额限速，等会儿再试",
    }.get(status, "上游报错")
    return f"HTTP {status} {hint} | {body[:200]}"


def describe(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    provider = (cfg.get("provider") or "").lower()
    preset = PROVIDERS.get(provider, {})
    env_name = cfg.get("api_key_env") or preset.get("api_key_env") or f"{provider.upper()}_API_KEY"
    has_key = bool((os.environ.get(env_name) or "").strip())
    source = "环境变量" if has_key else "未找到"
    if not has_key:
        kf = cfg.get("api_key_file") or ""
        if kf and os.path.exists(kf):
            has_key, source = True, "key 文件"
        else:
            try:
                from secret_store import load_key
                if load_key(provider):
                    has_key, source = True, "本机加密存储"
            except Exception:
                pass
    if not has_key:
        cred_name = CREDENTIAL_REF_NAMES.get(provider)
        if cred_name:
            refs = _read_credential_refs(cfg.get("credentials_file") or DEFAULT_CONFIG["credentials_file"])
            if (refs.get(cred_name) or "").strip():
                has_key, source = True, f"本机凭据 refs.{cred_name}"
    if provider == "ollama":
        has_key, source = True, "本地服务"
    return (f"供应商 {provider} | 模型 {build_model(cfg)} | 地址 {build_endpoint(cfg)} | "
            f"key 来源 {source}（{env_name}）")


# ---------------- 交互式配置（菜单里用） ----------------
def _read_secret(prompt: str) -> str:
    """读敏感输入：控制台不回显；不是控制台（管道/重定向）时退回普通 input。"""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return input(prompt).strip()
    except Exception:
        pass
    try:
        return getpass.getpass(prompt).strip()
    except Exception:
        return input(prompt).strip()


def _ask(prompt: str, default: str = "", show_default: bool = True) -> str:
    tip = f"（回车 = {default}）" if (show_default and default) else ""
    val = input(f"{prompt}{tip}: ").strip()
    return val or default


def edit_config_interactive(cfg: dict | None = None, path: str = CONFIG_FILE) -> dict:
    """交互式设置供应商 / 模型 / 地址 / key。key 用 DPAPI 加密存本机，不进项目文件。"""
    cfg = dict(cfg or load_config(path))
    from pretty import section, table

    print(section("设置 AI 接口"))
    rows = []
    for name, preset in PROVIDERS.items():
        rows.append([name, preset.get("model") or "—",
                     preset.get("base_url", "") + preset.get("path", ""),
                     PROVIDER_HINT.get(name, "")])
    rows.append(["custom", "自己填", "自己填", PROVIDER_HINT["custom"]])
    print(table(["供应商", "默认模型", "接口地址", "说明"], rows))

    cur = (cfg.get("provider") or "zhipu").lower()
    name = _ask(f"用哪个供应商？（当前 {cur}）", cur, show_default=False)
    if name not in PROVIDERS and name != "custom":
        print(f"没这个供应商：{name}。可选：{', '.join(list(PROVIDERS) + ['custom'])}")
        return cfg
    apply_provider(cfg, name)

    preset = PROVIDERS.get(name, {})
    if name == "magpie":
        print("  Magpie 路由组：")
        print("    1. group/group-4  每日更新（默认）")
        print("    2. group/group    达利特")
        route = _ask("选哪个路由组？（回车 = 1 每日更新）", "1")
        cfg["model"] = MAGPIE_ROUTES["dalit"][0] if route.strip() == "2" else MAGPIE_ROUTES["daily"][0]
    else:
        default_model = cfg.get("model") or preset.get("model") or ""
        cfg["model"] = _ask("模型名（回车用默认）", default_model) or None

    default_base = cfg.get("base_url") or preset.get("base_url") or ""
    base = _ask("接口地址 base_url", default_base)
    if base:
        cfg["base_url"] = base.rstrip("/")
    elif preset.get("base_url"):
        cfg["base_url"] = None
    default_path = cfg.get("path") or preset.get("path") or "/chat/completions"
    api_path = _ask("接口路径 path", default_path)
    if api_path:
        cfg["path"] = api_path if api_path.startswith("/") else "/" + api_path
    elif preset.get("path"):
        cfg["path"] = None

    # key
    if name == "ollama":
        print("本机 Ollama 不需要 key。")
    else:
        hint = preset.get("api_key_env") or f"{name.upper()}_API_KEY"
        have = ""
        try:
            from secret_store import load_key
            have = load_key(name)
        except Exception:
            pass
        state = "已保存（加密）" if have else "没设置"
        print(f"\nAPI key（{hint}）：当前 {state}")
        print("  1) 输入新的 key —— 用 Windows 加密存到本机（不写进项目文件）")
        print("  2) 跳过 —— 用环境变量 / key 文件 / 本机凭据里的")
        print("  3) 删除本机已存的 key")
        act = _ask("选哪个？（回车 = 2）", "2")
        if act == "1":
            key = _read_secret(f"粘贴 {hint}（输入不显示）: ")
            if key:
                from secret_store import save_key
                p = save_key(name, key)
                print(f"已加密保存到：{p}")
            else:
                print("没输入内容，key 未修改。")
        elif act == "3":
            try:
                from secret_store import delete_key
                print("已删除。" if delete_key(name) else "本机没有存这个 key。")
            except Exception as e:
                print(f"删除失败：{e}")

    save_config(cfg, path)
    print(f"\n配置已写入 {os.path.basename(path)}（不含 key 明文）。")
    print(f"当前：{describe(cfg)}")
    return cfg
