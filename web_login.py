"""好策登录 + 状态核查（只读，不写任何业务接口）。

用法：
    python web_login.py              # 登录并保存 cookie 到 _uhao.txt
    python web_login.py --status     # 优先用本地 cookie，失效则重新登录，然后打印阅读统计
    python web_login.py --fresh      # 强制重新登录

凭据从环境变量读取，避免写死在文件里：
    $env:HC_OPENID="..."; $env:HC_PSW="..."
"""
import os
import sys
import json
import time
import requests

BASE = "https://appclient.haoce.com"
COOKIE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_uhao.txt")
UA = ("Mozilla/5.0 (Linux; Android 10; XIAOMI Build/QKQ1.190918.001; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/80.0.3987.99 "
      "Mobile Safari/537.36 Html5Plus/1.0 (Immersed/32.0)")


def mb(wid="haoce_main_v2"):
    return {
        "MB_time": int(time.time()),
        "MB_version": "1.2.8",
        "MB_os[android]": "True",
        "MB_os[version]": "10",
        "MB_os[isBadAndroid]": "False",
        "MB_os[plus]": "True",
        "MB_uuid": "",
        "MB_wid": wid,
    }


def headers(referer_page="v2home", origin=BASE):
    return {
        "Accept": "application/json",
        "X-Display": "json",
        "Origin": origin,
        "Referer": f"{BASE}/app/page/{referer_page}",
        "User-Agent": UA,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Requested-With": "XMLHttpRequest",
    }


def new_session():
    return requests.Session()


def load_cookie(s):
    """本地 cookie 复用；返回是否读到文件。"""
    if not os.path.exists(COOKIE_FILE):
        return False
    try:
        with open(COOKIE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for c in data.get("cookies", []):
            s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
        return True
    except Exception as e:
        print(f"[cookie] 读取失败: {type(e).__name__}: {e}")
        return False


def save_cookie(s):
    snap = {
        "saved_at": int(time.time()),
        "cookies": [
            {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
            for c in s.cookies
        ],
    }
    tmp = COOKIE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False)
    os.replace(tmp, COOKIE_FILE)
    print(f"[cookie] 已保存 {len(snap['cookies'])} 项 -> {COOKIE_FILE}")


def is_logged_in(s):
    """用 /book/me/v2me 探活：error==0 说明登录态有效。"""
    try:
        r = s.post(BASE + "/book/me/v2me", data=mb(), headers=headers(), timeout=20)
        return r.json().get("error") == 0
    except Exception:
        return False


def login(s):
    data = {"openid": os.environ.get("HC_OPENID", ""), "psw": os.environ.get("HC_PSW", "")}
    if not data["openid"] or not data["psw"]:
        sys.exit("缺少凭据：先设 $env:HC_OPENID / $env:HC_PSW")
    data.update(mb())
    r = s.post(BASE + "/index/login/post", data=data,
               headers=headers(origin="https://www.haoce.com"), timeout=20)
    j = r.json()
    if j.get("error") != 0:
        sys.exit(f"登录失败 error={j.get('error')} des={j.get('error_des')!r}")
    print("[login] OK（网页口 /index/login/post）")
    save_cookie(s)
    return s


def fmt_hms(sec):
    sec = int(sec)
    return f"{sec // 3600}h{(sec % 3600) // 60:02d}m{sec % 60:02d}s ({sec}s)"


def status(s, book_id=None, detail_only=False):
    """打印账号阅读状态：人话表格，别再 dump 原始字段。"""
    from pretty import fmt_dur, fmt_num, mark, section, table, truncate

    if not detail_only:
        j = s.post(BASE + "/book/me/v2me", data=mb(), headers=headers(), timeout=20).json()
        tj = j.get("data", {}).get("tj", {})
        v = tj.get("view", {})
        today = tj.get("today", {})

    if not detail_only:
        print(section("阅读总览"))
        print(table(
            ["指标", "数值"],
            [["累计阅读时长", fmt_dur(v.get("time", 0))],
             ["读完书目", f"{v.get('finish', 0)} / {v.get('novel_cnt', 0)} 本"],
             ["章节数", f"{v.get('cp', 0)} 章"],
             ["累计字数", f"{fmt_num(v.get('word', 0))} 字"],
             ["今日阅读", fmt_dur(today.get("time_today", 0))],
             ["今日排名", str(today.get("rank") or "—")]],
            aligns=["<", ">"]))

    b = s.post(BASE + "/book/user/", data=mb("v2bookMy"),
               headers=headers("v2bookMy"), timeout=20).json()
    books = b.get("data", {}).get("me_book", [])
    if books and not detail_only:
        print(section("书目任务"))
        rows = []
        for it in books:
            bj = it.get("book_id_merge", {})
            pairs = [
                ("讨论帖", bj.get("user_topic"), it.get("topic_cnt")),
                ("讨论回复", bj.get("user_comment"), it.get("comment_cnt")),
                ("朗读", bj.get("tag_3_config"), it.get("tag_3_cnt")),
                ("读书报告", bj.get("tag_5_config"), it.get("tag_5_cnt")),
                ("摘抄", bj.get("tag_6_config"), it.get("tag_6_cnt")),
            ]
            cells = []
            for name, need, have in pairs:
                need_i = int(need or 0)
                have_i = int(have or 0)
                if need_i <= 0:
                    continue
                cells.append(f"{name} {have_i}/{need_i} {mark(have_i, need_i)}")
            rows.append([it.get("book_id"), truncate(bj.get("book") or "", 80),
                         "  ".join(cells) or "无要求"])
        print(table(["书号", "书名", "任务完成情况"], rows, aligns=[">", "<", "<"]))

    if not book_id:
        book_id = books[0].get("book_id") if books else None
    if not book_id:
        return
    r = s.post(BASE + "/app/bookOne/detail/" + str(book_id), data=mb("bookOne"),
               headers=headers("bookOne"), timeout=20).json()
    isbn = r.get("data", {}).get("book", {}).get("isbn", {})
    novel_id = isbn.get("novel_id")
    g = s.post(BASE + f"/book/novel/getView/{novel_id}", data=mb("bookOne"),
               headers=headers("readerFull"), timeout=20).json()
    vlist = g.get("data", {}).get("vList", {}) or {}
    tot = sum(int(x.get("dtime") or 0) for x in vlist.values())
    rows = []
    for _, x in sorted(vlist.items(), key=lambda kv: kv[1].get("cp_id", "")):
        dtime = int(x.get("dtime") or 0)
        prog = int(x.get("progress") or 0)
        rows.append([x.get("cp_id"), fmt_dur(dtime), f"{fmt_num(x.get('word', 0))} 字",
                     f"{prog / 100:.0f}%", "✔" if prog >= 10000 else "✘"])
    if rows:
        print(section(f"章节明细（书 {book_id}，共 {len(rows)} 章，"
                     f"累计 {fmt_dur(tot)}）"))
        print(table(["章节", "阅读时长", "字数", "进度", "读完"],
                    rows, aligns=[">", ">", ">", ">", "^"]))



def main():
    fresh = "--fresh" in sys.argv
    s = new_session()
    if not fresh and load_cookie(s) and is_logged_in(s):
        print("[cookie] 本地 cookie 仍有效，跳过登录")
    else:
        login(s)
    status(s)


if __name__ == "__main__":
    main()
