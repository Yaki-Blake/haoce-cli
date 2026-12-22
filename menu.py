import tts_config

"""好策刷时长 - 交互式菜单。

只依赖 Python + requests。菜单：登录 / 看时长 / 刷时长 / 退出。
"""
import os
import sys
import getpass
import subprocess

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import web_login

HERE = os.path.dirname(os.path.abspath(__file__))


def do_login():
    print("\n--- 登录 ---")
    openid = input("账号（手机号/学号）: ").strip()
    if not openid:
        print("账号不能为空，已取消。")
        return
    psw = getpass.getpass("密码（输入不显示）: ").strip()
    if not psw:
        print("密码不能为空，已取消。")
        return
    os.environ["HC_OPENID"] = openid
    os.environ["HC_PSW"] = psw
    s = web_login.new_session()
    try:
        web_login.login(s)          # 成功会保存 cookie 到 _uhao.txt
        print("登录成功，cookie 已保存。")
    except SystemExit as e:
        print(f"登录失败：{e}")
    except Exception as e:
        print(f"登录出错：{type(e).__name__}: {e}")


def do_score():
    print("\n--- 成绩单（老师打分 + 各项完成度）---")
    run([sys.executable, "-u", os.path.join(HERE, "tasks.py"), "score"])


def do_usb_cookie():
    print("\n--- USB 提取 cookie（手机 Chrome 已登录好策）---")
    run([sys.executable, "-u", os.path.join(HERE, "usb_cookie.py")])


def do_ai_config():
    print("\n--- 设置 AI 接口（供应商 / 模型 / 地址 / key）---")
    try:
        from ai_client import edit_config_interactive
        edit_config_interactive()
    except Exception as e:
        print(f"配置出错：{type(e).__name__}: {e}")
        return
    if input("现在测一下接口通不通？（输入 y 测试 / 直接回车跳过）: ").strip().lower() == "y":
        run([sys.executable, "-u", os.path.join(HERE, "ai_task.py"), "--test"])


def show_books_progress():
    """列全部书架书的任务进度（排好序、带序号），返回选中的书号或 None。"""
    import asyncio
    from haoce import HaoCe
    from tasks import load_cookie
    from pretty import fmt_dur, table, truncate
    from ai_task import get_gates

    async def fetch():
        h = HaoCe("cli", "unused", cookie=load_cookie())
        try:
            books = await h.get_books()
            gates = {}
            for ub in books:
                gates[str(ub.book_id)] = await get_gates(h, str(ub.book_id))
            st = await h.get_read_status()
        finally:
            await h.close()
        return books, gates, st

    try:
        books, gates, st = asyncio.run(fetch())
    except Exception as e:
        print(f"读书架出错：{type(e).__name__}: {e}")
        return None, None

    pairs = [("topic", "讨论"), ("reply", "回复"), ("reading", "朗读"),
             ("report", "报告"), ("excerpt", "摘抄")]
    enriched = []
    for ub in books:
        bid = str(ub.book_id)
        name = getattr(ub.book_info, "name", "") or ""
        g = gates.get(bid, {}) or {}
        need = g.get("need", {}) or {}
        have = g.get("have", {}) or {}
        rt = int(g.get("read_time", 0) or 0)
        cells = []
        miss = 0
        for key, _ in pairs:
            n = int(need.get(key, 0) or 0)
            hv = int(have.get(key, 0) or 0)
            cells.append("—" if (not n or hv >= n) else f"{hv}/{n}✘")
            if n and hv < n:
                miss += n - hv
        enriched.append((bid, name, rt, cells, miss))
    enriched.sort(key=lambda x: (-x[4], x[0]))

    print("\n--- 全部书目任务进度（缺得多的排前面）---")
    if not enriched:
        print("书架上没有书。")
        return None, None
    if st is not None:
        print(f"累计阅读时长：{fmt_dur(getattr(st, 'time', 0))}   今日阅读：{fmt_dur(getattr(st, 'today_time', 0))}")
    rows = [[str(i), bid, truncate(name, 80), fmt_dur(rt) if rt else "—"] + cells
            for i, (bid, name, rt, cells, _) in enumerate(enriched, 1)]
    print(table(["#", "书号", "书名", "阅读时长"] + [p[1] for p in pairs], rows,
                aligns=[">", ">", "<", ">", ">", ">", ">", ">", ">"]))
    all_bids = [b[0] for b in enriched]
    choice = input("填序号看某本书详细进度（回车 = 展示全部书籍）: ").strip()
    if not choice:
        return "all", all_bids
    if choice.isdigit():
        n = int(choice)
        if 1 <= n <= len(enriched):
            return enriched[n - 1][0], all_bids
    print("填序号就行。")
    return None, all_bids


def _show_book_detail(bid):
    """展开单本书的详细进度：门槛表。"""
    print(f"\n--- 书号 {bid} 的详细进度 ---")
    run([sys.executable, "-u", os.path.join(HERE, "tasks.py"), "gates", "--book", bid])

def do_progress():
    """看书目进度：默认列全部书，选序号看单本，回车看全部书的详情。"""
    choice, all_bids = show_books_progress()
    if not choice:
        return
    if choice == "all":
        for bid in all_bids:
            _show_book_detail(bid)
    else:
        _show_book_detail(choice)


def show_shelf_and_pick():
    """列当前书架（在读清单）+ 我的各项缺口，让用户挑一本，返回书号。"""
    import asyncio
    from haoce import HaoCe
    from tasks import load_cookie
    from pretty import table, truncate
    from ai_task import get_gates

    async def fetch():
        h = HaoCe("cli", "unused", cookie=load_cookie())
        try:
            books = await h.get_books()
            gates = {}
            for ub in books:
                gates[str(ub.book_id)] = await get_gates(h, str(ub.book_id))
        finally:
            await h.close()
        return books, gates

    try:
        books, gates = asyncio.run(fetch())
    except Exception as e:
        print(f"读书架出错：{type(e).__name__}: {e}")
        return None

    rows = []
    order = []
    for idx, ub in enumerate(books, 1):
        bid = str(ub.book_id)
        order.append(bid)
        name = truncate(getattr(ub.book_info, "name", "") or "", 80)
        g = gates.get(bid, {})
        need = g.get("need", {})
        have = g.get("have", {})
        pairs = [
            ("topic", "讨论"), ("reply", "回复"), ("reading", "朗读"),
            ("report", "报告"), ("excerpt", "摘抄"),
        ]
        cells = []
        for key, _ in pairs:
            n = need.get(key, 0) or 0
            hv = have.get(key, 0) or 0
            cells.append("—" if not n or hv >= n else f"{hv}/{n}✘")
        rows.append([str(idx), bid, name] + cells)

    print("\n--- 我的书架（当前在读）---")
    if not rows:
        print("书架上没有书。")
        return None
    print(table(["#", "书号", "书名", "讨论", "回复", "朗读", "报告", "摘抄"], rows,
                aligns=[">", ">", "<", ">", ">", ">", ">", ">"]))
    choice = input("选哪本？填序号或书号（回车取消）: ").strip()
    if not choice:
        return None
    if choice.isdigit():
        n = int(choice)
        if 1 <= n <= len(order):
            return order[n - 1]
        return choice
    print("填序号或书号（都只要数字）。")
    return None

def do_ai_task():
    print("\n--- AI 做题（用大模型写内容，默认只生成不提交）---")
    book = show_shelf_and_pick()
    if not book:
        return
    print(f"  已选书号 {book}")
    print("  做哪项？填序号，多个用逗号分隔（回车 = 全部都做）")
    print("    1. 发起讨论帖 topic")
    print("    2. 回复他人帖 reply")
    print("    3. 摘抄 excerpt")
    print("    4. 读书报告 report")
    print("    5. 朗读 reading")
    raw = input("  做哪几项？（回车 = 全部）: ").strip()
    KIND_BY_NO = {"1": "topic", "2": "reply", "3": "excerpt", "4": "report", "5": "reading"}
    if not raw:
        kind = "all"
    else:
        mapped = []
        for x in [s.strip() for s in raw.replace("，", ",").split(",") if s.strip()]:
            if x in KIND_BY_NO:
                mapped.append(KIND_BY_NO[x])
            elif x in {"topic", "reply", "excerpt", "report", "reading", "all"}:
                mapped.append(x)
            else:
                print(f"    不认识的选项「{x}」，已忽略")
        kind = ",".join(dict.fromkeys(mapped)) or "all"
    cnt = input("每项写几条？（回车 = 3，想多交就填大点）: ").strip() or "3"
    cmd = [sys.executable, "-u", os.path.join(HERE, "ai_task.py"),
           "--book", book, "--kind", kind, "--count", cnt]
    go = input("要真的发到平台上吗？输入 y 确认（直接回车 = 只看内容不提交）: ").strip().lower()
    if go == "y":
        cmd.append("--go")
        print("已选择真提交。")
    else:
        print("演练模式：一个请求都不会发到平台。")
    run(cmd)
    if go == "y":
        run([sys.executable, "-u", os.path.join(HERE, "tasks.py"),
             "gates", "--book", book])


def do_tts_key():
    """设置语音合成（TTS）供应商和 API key（DPAPI 加密存本机）。"""
    print("\n--- 设置语音合成接口（TTS API key）---")
    try:
        from tts_config import edit_tts_config_interactive
        edit_tts_config_interactive()
    except Exception as e:
        print(f"配置出错：{type(e).__name__}: {e}")


def do_voice():
    """调用本地音色管理脚本（切换 / 添加好策朗读音色）。"""
    venv_py = r"F:\devenv\cosyvoice-venv\Scripts\python.exe"
    script = os.path.join(HERE, "haoce_voice.py")
    if not os.path.exists(venv_py):
        venv_py = sys.executable
    try:
        subprocess.run([venv_py, "-u", script], cwd=HERE, check=False)
    except Exception as e:
        print(f"执行出错：{type(e).__name__}: {e}")

def run(cmd):
    try:
        subprocess.run(cmd, cwd=HERE, check=False)
    except Exception as e:
        print(f"执行出错：{type(e).__name__}: {e}")


def wait_any_key():
    """等用户按任意键再关窗；stdin 不是控制台（管道/重定向）时直接返回。"""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return
    except Exception:
        return
    try:
        import msvcrt
        msvcrt.getch()      # 控制台单键，不回显
    except Exception:
        try:
            input()
        except Exception:
            pass


def do_brush():
    print("\n--- 开始刷时长 ---")
    s = web_login.new_session()
    if not (web_login.load_cookie(s) and web_login.is_logged_in(s)):
        print("未登录或 cookie 已失效，请先选 1 登录。")
        return
    book = show_shelf_and_pick()
    if not book:
        return
    raw = input("要刷多少秒（3600=1小时，7200=2小时，直接回车=3600）: ").strip()
    if not raw:
        raw = "3600"
    try:
        sec = int(raw)
        if sec <= 0:
            raise ValueError
    except ValueError:
        print("秒数不合法，已取消。")
        return
    # 后台脱离启动：关掉本窗口后子进程照常跑，输出写日志留痕
    log_path = os.path.join(HERE, "brush_latest.log")
    cmd = [sys.executable, "-u", os.path.join(HERE, "brush_time.py"),
           "--book", book, "--target", str(sec), "--write"]
    flags = 0
    if os.name == "nt":
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200))
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"   # 日志按 utf-8 读不乱码
    with open(log_path, "w", encoding="utf-8") as log:
        subprocess.Popen(cmd, cwd=HERE, creationflags=flags, env=env,
                         stdin=subprocess.DEVNULL, stdout=log,
                         stderr=subprocess.STDOUT, close_fds=True)
    from datetime import datetime, timedelta
    eta = datetime.now() + timedelta(seconds=sec)
    h = sec // 3600
    mi = sec % 3600 // 60
    dur = (f"{h} 小时 {mi} 分" if h and mi else f"{h} 小时" if h else f"{mi} 分钟")
    print(f"\n后台服务已挂起，打算刷 {dur}（书号 {book}）")
    print(f"预计结束时间：{eta.strftime('%Y-%m-%d %H:%M')}（实际可能有几分钟浮动）")
    print("当前页面可以关闭了")
    print("点击任意键关闭当前页面")
    sys.stdout.flush()
    wait_any_key()          # 等用户自己按键再关窗
    sys.exit(42)  # 特殊退出码：bat 里 pause 等任意键后关窗



def do_tts_key():
    """为语音合成供应商设置 API key。"""
    print("-" * 50)
    print("  供应商：")
    print("  1. OpenAI 兼容接口（默认智谱 GLM）")
    print("  2. CosyVoice 官方")
    print("  3. 通义千问（阿里）")
    print("  0. 本地 Qwen3-TTS（无需 key）")
    k = input("  选择：").strip()
    if k == "0":
        provider = "local"
    elif k == "1":
        provider = "openai"
    elif k == "2":
        provider = "cosyvoice"
    elif k == "3":
        provider = "tongyi"
    else:
        print("  无效选择")
        return
    key = input("  请粘贴 API key：").strip()
    if not key:
        print("  未输入 key")
        return
    if tts_config.set_tts_key(provider, key):
        print("  已保存（加密存入 %LOCALAPPDATA%\\haoce_ai\\）")
    else:
        print("  保存失败")
def main():
    while True:
        print("\n========== 好策刷时长 + 做题 ==========")
        print("  1. 登录（账号 + 密码）")
        print("  2. 看书目进度（全部书任务进度，选序号看详情）")
        print("  3. 开始刷时长")
        print("  4. AI 做题（写讨论 / 回复 / 摘抄 / 报告 / 朗读）")
        print("  5. 成绩单（老师打分 + 完成度）")
        print("  6. USB 提取 cookie（网页登录失效时用手机）")
        print("  7. 换朗读音色（男声 / 女声 / 添加新音色）")
        print("  8. 设置 AI 接口（key / 地址 / 模型）")
        print("  9. 设置语音合成接口（TTS API key）")
        print("  0. 退出")
        choice = input("请选择: ").strip()
        if choice == "1":
            do_login()
        elif choice == "2":
            do_progress()
        elif choice == "3":
            do_brush()
        elif choice == "4":
            do_ai_task()
        elif choice == "5":
            do_score()
        elif choice == "6":
            do_usb_cookie()
        elif choice == "7":
            do_voice()
        elif choice == "8":
            do_ai_config()
        elif choice == "9":
            do_tts_key()
        elif choice == "0":
            print("bye")
            break
        else:
            print("无效选项，请重新输入。")


if __name__ == "__main__":
    main()
