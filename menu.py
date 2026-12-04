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


def do_gates():
    print("\n--- 做题还差多少（各项达标情况）---")
    run([sys.executable, "-u", os.path.join(HERE, "tasks.py"), "gates"])


def do_score():
    print("\n--- 成绩单（老师打分 + 各项完成度）---")
    run([sys.executable, "-u", os.path.join(HERE, "tasks.py"), "score"])


def do_usb_cookie():
    print("\n--- USB 提取 cookie（手机 Chrome 已登录好策）---")
    run([sys.executable, "-u", os.path.join(HERE, "usb_cookie.py")])


def do_ai_books():
    print("\n--- 课程里还有缺口的书 ---")
    run([sys.executable, "-u", os.path.join(HERE, "ai_task.py"), "--books"])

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


def do_ai_task():
    print("\n--- AI 做题（用大模型写内容，默认只生成不提交）---")
    book = input("做哪本书？填书号（先选菜单 8 能看到全部有缺口的书）: ").strip()
    if not book.isdigit():
        print("书号是纯数字，回菜单选 8 看一眼再填。")
        return
    print("  可选：讨论帖 topic、讨论回复 reply、摘抄 excerpt、读书报告 report、朗读 reading")
    kind = input("做哪几项？逗号分隔（回车 = 全部都做）: ").strip() or "all"
    cnt = input("每项最多写几条？（回车 = 3）: ").strip() or "3"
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


def do_status():
    print("\n--- 当前时长 / 阅读情况 ---")
    s = web_login.new_session()
    if not (web_login.load_cookie(s) and web_login.is_logged_in(s)):
        print("未登录或 cookie 已失效，请先选 1 登录。")
        return
    try:
        web_login.status(s)
    except Exception as e:
        print(f"查询出错：{type(e).__name__}: {e}")


def do_brush():
    print("\n--- 开始刷时长 ---")
    s = web_login.new_session()
    if not (web_login.load_cookie(s) and web_login.is_logged_in(s)):
        print("未登录或 cookie 已失效，请先选 1 登录。")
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
           "--target", str(sec), "--write"]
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
    print("\n后台服务已挂起，当前页面可以关闭了")
    print("点击任意键关闭当前页面")
    sys.stdout.flush()
    wait_any_key()          # 等用户自己按键再关窗
    sys.exit(42)  # 特殊退出码：bat 里 pause 等任意键后关窗


def main():
    while True:
        print("\n========== 好策刷时长 + 做题 ==========")
        print("  1. 登录（账号 + 密码）")
        print("  2. 看阅读情况（时长 / 字数 / 章节）")
        print("  3. 开始刷时长")
        print("  4. 看做题完成度（各项还差多少）")
        print("  5. USB 提取 cookie（网页登录失效时用手机）")
        print("  6. 看成绩单（老师打分 + 完成度）")
        print("  7. AI 做题（写讨论 / 回复 / 摘抄 / 报告 / 朗读）")
        print("  8. 看课程里哪些书还差任务")
        print("  9. 设置 AI 接口（key / 地址 / 模型）")
        print("  0. 退出")
        choice = input("请选择: ").strip()
        if choice == "1":
            do_login()
        elif choice == "2":
            do_status()
        elif choice == "3":
            do_brush()
        elif choice == "4":
            do_gates()
        elif choice == "5":
            do_usb_cookie()
        elif choice == "6":
            do_score()
        elif choice == "7":
            do_ai_task()
        elif choice == "8":
            do_ai_books()
        elif choice == "9":
            do_ai_config()
        elif choice == "0":
            print("bye")
            break
        else:
            print("无效选项，请重新输入。")


if __name__ == "__main__":
    main()
