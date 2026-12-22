"""语音合成 API key 配置与存储。

通过 `set_tts_key()` 可为不同供应商配置 key，存储于 %LOCALAPPDATA%\haoce_ai\ 下的密文文件，明文不进仓库。
"""
import os, sys

def _data_dir():
    """返回 %LOCALAPPDATA%\haoce_ai\ 目录路径。"""
    d = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
    p = os.path.join(d, "haoce_ai")
    os.makedirs(p, exist_ok=True)
    return p


def _key_file(provider):
    """返回某供应商 key 的密文文件路径。"""
    return os.path.join(_data_dir(), f"tts_{provider}_key.dat")


def _encrypt(plain):
    """使用 Windows DPAPI 加密明文，返回 base64 字符串。"""
    import ctypes, base64
    blob = plain.encode("utf-16-le")
    encrypted = ctypes.windll.crypt32.CryptProtectData(
        ctypes.create_string_buffer(blob), None, None, None, None, 0, None
    )
    if not encrypted:
        raise RuntimeError("DPAPI encryption failed")
    return base64.b64encode(encrypted.contents).decode("ascii")


def _decrypt(cipher_b64):
    """解密 DPAPI 密文，返回明文。"""
    import ctypes, base64
    blob = base64.b64decode(cipher_b64)
    decrypted = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.create_string_buffer(blob), None, None, None, None, 0, None
    )
    if not decrypted:
        raise RuntimeError("DPAPI decryption failed")
    return decrypted.contents.decode("utf-16-le")


def set_tts_key(provider, key):
    """为指定供应商设置 API key（加密存储）。"""
    if provider.lower() == "local":
        # local 不存储 key，仅写入配置表示切回本地
        return True
    try:
        cipher = _encrypt(key)
        with open(_key_file(provider), "w", encoding="ascii") as f:
            f.write(cipher)
        return True
    except Exception as e:
        print(f"加密失败：{e}", file=sys.stderr)
        return False


def get_tts_key(provider):
    """获取某供应商的 API key（若已设置）。"""
    if provider.lower() == "local":
        return ""
    try:
        p = _key_file(provider)
        if not os.path.exists(p):
            return ""
        with open(p, encoding="ascii") as f:
            return _decrypt(f.read().strip())
    except Exception as e:
        print(f"解密失败：{e}", file=sys.stderr)
        return ""


def clear_tts_key(provider):
    """删除某供应商的 API key。"""
    p = _key_file(provider)
    if os.path.exists(p):
        os.remove(p)

# 调试：直接运行此文件可列出所有已存 key
if __name__ == "__main__":
    for p in ["openai", "cosyvoice", "tongyi"]:
        print(f"{p}: {"(已设置)" if get_tts_key(p) else "(未设置)"}")