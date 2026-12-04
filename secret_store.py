# -*- coding: utf-8 -*-
"""本机凭据存储：API key 用 Windows DPAPI 加密后落盘。

为什么要加密：
    key 直接写进项目目录等于明文躺在磁盘上。这个模块用 DPAPI
    （CryptProtectData，用户级）加密，密文只有当前 Windows 账号能解开，
    换账号/换机器都解不开；文件本身也放在 %LOCALAPPDATA%，不在项目里。

依赖：只用 ctypes 调 crypt32，不额外装包。
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> DATA_BLOB:
    buf = ctypes.create_string_buffer(data)
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _store_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "haoce_ai")


def key_path(provider: str) -> str:
    """某个供应商的 key 密文文件路径。"""
    safe = "".join(ch for ch in (provider or "default").lower() if ch.isalnum() or ch in "-_")
    return os.path.join(_store_dir(), f"key_{safe or 'default'}.dat")


def protect(data: bytes) -> bytes:
    """DPAPI 加密（当前用户作用域）。"""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    inbuf = _blob(data)
    outbuf = DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(inbuf), None, None, None, None, 0,
                                    ctypes.byref(outbuf)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outbuf.pbData, outbuf.cbData)
    finally:
        kernel32.LocalFree(outbuf.pbData)


def unprotect(data: bytes) -> bytes:
    """DPAPI 解密。"""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    inbuf = _blob(data)
    outbuf = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(inbuf), None, None, None, None, 0,
                                      ctypes.byref(outbuf)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outbuf.pbData, outbuf.cbData)
    finally:
        kernel32.LocalFree(outbuf.pbData)


def save_key(provider: str, key: str) -> str:
    """加密保存 key，返回密文文件路径。"""
    path = key_path(provider)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    blob = protect((key or "").strip().encode("utf-8"))
    with open(path, "wb") as f:
        f.write(blob)
    return path


def load_key(provider: str) -> str:
    """读回并解密 key；没有 / 解不开返回空串。"""
    path = key_path(provider)
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "rb") as f:
            return unprotect(f.read()).decode("utf-8").strip()
    except Exception:
        return ""


def delete_key(provider: str) -> bool:
    path = key_path(provider)
    if os.path.exists(path):
        os.remove(path)
        return True
    return False
