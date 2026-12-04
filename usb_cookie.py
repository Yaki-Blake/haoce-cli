# -*- coding: utf-8 -*-
"""通过 USB 调试从手机 Chrome 提取好策 _UHAO Cookie (免 root).

原理: 好策读书模块是 appclient.haoce.com 的 H5, 鉴权只靠 _UHAO Cookie.
      手机 Chrome 打开同域页面登录后, 用 Chrome DevTools Protocol (CDP) 直接读 cookie.
      需要手机 Chrome 已开启 "USB 调试"(开发者选项里)。

用法:
  python usb_cookie.py            # 自动发现设备并提取
  python usb_cookie.py --check    # 只检查环境, 不提取

退出码: 0 成功 / 1 环境问题 / 2 未登录 / 3 CDP 失败
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HAOCE_HOST = "appclient.haoce.com"
LOGIN_URL = f"https://{HAOCE_HOST}/login"
HOME_URL = f"https://{HAOCE_HOST}/app/page/v2home"
PORT = 9222
# adb 查找顺序：HC_ADB 环境变量 → PATH → 常见模拟器自带
ADB_CANDIDATES = [
    os.environ.get("HC_ADB") or "adb",
    r"C:\Program Files\Netease\MuMu\emulator\nemu\vmonitor\bin\adb.exe",
    r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe",
]


def adb(*args, timeout=30):
    """跑 adb 命令, 返回 (rc, out)."""
    for exe in ADB_CANDIDATES:
        try:
            p = subprocess.run([exe, *args], capture_output=True, text=True,
                               timeout=timeout, encoding="utf-8", errors="ignore")
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            return -1, "timeout"
    return -1, "adb not found"


def pick_adb():
    for exe in ADB_CANDIDATES:
        try:
            p = subprocess.run([exe, "version"], capture_output=True, text=True, timeout=10)
            if p.returncode == 0:
                return exe
        except Exception:
            continue
    return None


def check_env():
    exe = pick_adb()
    print("[1] adb:", exe or "NOT FOUND")
    if not exe:
        print("    -> 装 platform-tools 或把 adb 加进 PATH")
        return None
    rc, out = adb("devices")
    print("[2] adb devices:")
    print("   ", out.strip().replace("\n", "\n    "))
    devices = [l.split("\t")[0] for l in out.splitlines()
               if "\tdevice" in l]
    if not devices:
        print("    -> 手机没连/没开USB调试/没授权弹窗。检查: 开发者选项->USB调试 已开, "
              "插线后手机上点『允许USB调试』")
        return None
    print("    device:", devices[0])
    return exe


def ensure_chrome_running():
    """确保手机 Chrome 打开好策页面, 从而暴露 chrome_devtools_remote socket."""
    rc, out = adb("shell", "cat /proc/net/unix")
    if "chrome_devtools_remote" in out:
        print("[3] chrome_devtools_remote: 已存在")
        return True
    print("[3] chrome_devtools_remote: 无, 尝试打开 Chrome 页面")
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW",
        "-d", HOME_URL, "com.android.chrome")
    for _ in range(10):
        time.sleep(2)
        rc, out = adb("shell", "cat /proc/net/unix")
        if "chrome_devtools_remote" in out:
            print("    已出现")
            return True
    print("    -> 仍未出现。手动在手机 Chrome 打开:", HOME_URL)
    print("       并在 Chrome 设置里确认已启用 USB 调试的设备可见性")
    return False


def forward_port():
    rc, out = adb("forward", f"tcp:{PORT}", "localabstract:chrome_devtools_remote")
    print(f"[4] adb forward tcp:{PORT} ->", "OK" if rc == 0 else f"FAIL {out.strip()}")
    return rc == 0


def cdp_json(path="/json"):
    url = f"http://127.0.0.1:{PORT}{path}"
    for _ in range(5):
        try:
            return json.loads(urllib.request.urlopen(url, timeout=10).read().decode())
        except Exception:
            time.sleep(1)
    return None


def find_haoce_page():
    pages = cdp_json()
    if not pages:
        print("[5] CDP /json 无响应")
        return None
    for p in pages:
        if HAOCE_HOST in (p.get("url") or ""):
            print("[5] 找到好策页面:", p["url"])
            return p
    print("[5] 没有好策页面, 现有页面:")
    for p in pages:
        print("     ", p.get("type"), p.get("url"))
    return None


def navigate(ws_url, url):
    """用 CDP 导航到指定 URL."""
    return asyncio.run(_cdp_cmd(ws_url, "Page.navigate", {"url": url}))


async def _cdp_cmd(ws_url, method, params=None):
    import websockets
    async with websockets.connect(ws_url, max_size=20 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
            if msg.get("id") == 1:
                return msg


async def get_cookies(ws_url):
    import websockets
    async with websockets.connect(ws_url, max_size=20 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Network.getAllCookies"}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
            if msg.get("id") == 1:
                return msg.get("result", {}).get("cookies", [])


def main():
    check_only = "--check" in sys.argv
    if not check_env():
        return 1
    if check_only:
        return 0
    if not ensure_chrome_running():
        return 1
    if not forward_port():
        return 1

    page = find_haoce_page()
    if not page:
        # 没有好策页, 主动打开登录页
        any_page = (cdp_json() or [{}])[0]
        if any_page.get("webSocketDebuggerUrl"):
            print("[5] 导航到登录页:", LOGIN_URL)
            navigate(any_page["webSocketDebuggerUrl"], LOGIN_URL)
            time.sleep(4)
            page = find_haoce_page()
    if not page:
        print("    无法获得好策页面 CDP 句柄")
        return 3

    try:
        cookies = asyncio.run(get_cookies(page["webSocketDebuggerUrl"]))
    except Exception as e:
        print("[6] CDP 取 cookie 失败:", repr(e))
        return 3

    haoce = [c for c in cookies if HAOCE_HOST in (c.get("domain") or "")]
    print(f"[6] 好策域 cookie: {len(haoce)} 个 ->", [c["name"] for c in haoce])
    uhao = next((c for c in haoce if c["name"] == "_UHAO"), None)
    if not uhao:
        print("    -> 没有 _UHAO, 页面还没登录。")
        print("       让用户在手机 Chrome 的登录页输入账号密码 (电脑不接触密码), 再重跑本脚本")
        return 2

    cookie_str = "_UHAO=" + uhao["value"]
    print(f"[7] _UHAO 长度: {len(uhao['value'])}")

    # 落盘 + 语义验活。格式与 web_login.py 一致（JSON 快照），brush_time.py 才认；
    # tasks.py 两种格式都能读。
    with open("_uhao.txt", "w", encoding="utf-8") as f:
        json.dump({"saved_at": int(time.time()),
                   "cookies": [{"name": c.get("name"), "value": c.get("value"),
                                "domain": c.get("domain"), "path": c.get("path", "/")}
                               for c in haoce]}, f, ensure_ascii=False)
    print("[8] 已写入 _uhao.txt")

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from haoce import HaoCe

    async def verify():
        h = HaoCe("usb", "unused", cookie=cookie_str)
        try:
            return await h.check_login_usable()
        finally:
            await h.close()

    chk = asyncio.run(verify())
    print("[9] 验活:", chk)
    return 0 if chk.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())