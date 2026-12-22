# -*- coding: utf-8 -*-
"""好策做题（讨论 / 回复 / 摘抄 / 朗读）命令行。

鉴权复用同目录 _uhao.txt（web_login.py / usb_cookie.py 写的那份都认）。

默认全部 dry_run：只做本地校验和字数核对，不发请求。加 --go 才真提交。

用法：
    python tasks.py gates   --book <书号>
    python tasks.py topics  --book <书号> --tag 0 --page 1
    python tasks.py reply   --book <书号> --topic-id <帖号> --text "..."  [--go]
    python tasks.py post    --book <书号> --tag 0  --title "..." --text "..." [--excerpt "..."] [--go]
    python tasks.py zhaichao --book <书号> --text "见解..." --excerpt "原文..." [--go]
    python tasks.py reading --book <书号> --text "朗读文本..." --audio x.amr [--go]
    python tasks.py status

字数口径复刻前端 HC.wordCount：连续 ASCII 记 1 词，每个 CJK 字符记 1 字。
门槛：讨论/回复/摘抄见解 >= 25；读书报告 >= 250。
"""
import argparse
import asyncio
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(HERE, "_uhao.txt")

sys.path.insert(0, HERE)
from haoce import HaoCe  # noqa: E402


def load_cookie():
    """兼容两种落盘格式：web_login.py 的 JSON 快照，或 usb_cookie.py 的裸 _UHAO=... 串。"""
    if not os.path.exists(COOKIE_FILE):
        sys.exit(f"缺少 {COOKIE_FILE}：先跑 web_login.py 登录，或 usb_cookie.py 取 cookie")
    raw = open(COOKIE_FILE, encoding="utf-8").read().strip()
    if raw.startswith("{"):
        data = json.loads(raw)
        for c in data.get("cookies", []):
            if c.get("name") == "_UHAO":
                return "_UHAO=" + c["value"]
        sys.exit("_uhao.txt 里没有 _UHAO 项，重新登录一次")
    return raw


def hc_word_count(text: str) -> int:
    s = re.sub(r"[\r\n]+|\s+|\u3000+", "龘", text)
    s = re.sub(r"[\x00-\xff]", "m", s)
    s = re.sub(r"m+", "*", s)
    s = re.sub(r"龘+", "", s)
    return len(s)


def _check_words(text, need, label):
    from pretty import mark

    wc = hc_word_count(text)
    ok = wc >= need
    print(f"  {label}：{wc} 词（门槛 {need}）{mark(wc, need)}"
          f"{'  不达标，不提交' if not ok else ''}")
    return ok


# ---------- 只读 ----------
async def cmd_gates(h, args):
    from pretty import bar, fmt_dur, mark, ratio, section, table

    detail = await h.get_book_detail(args.book)
    data = detail.get("data") or {}
    book = data.get("book") or {}
    join = data.get("bookJoin") or {}
    # 门槛两个位置都可能出现：book_opt 子字典（部分课程）或 book 平铺
    opt = data.get("book_opt") or book.get("book_opt") or {}

    def num(key, src=None):
        for s in ((src,) if src else ()) + (opt, book):
            try:
                v = int(s.get(key) or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            if v:
                return v
        return 0

    def cnt(key):
        try:
            return int(join.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    title = book.get("book") or args.book
    writer = book.get("book_writer") or ""
    rows = [
        ("讨论帖", num("user_topic"), cnt("topic_cnt"), num("word_topic")),
        ("讨论回复", num("user_comment"), cnt("comment_cnt"), num("word_comment")),
        ("朗读", num("tag_3_config"), cnt("tag_3_cnt"), num("word_3")),
        ("读书报告", num("tag_5_config"), cnt("tag_5_cnt"), num("word_5")),
        ("摘抄", num("tag_6_config"), cnt("tag_6_cnt"), num("word_6")),
    ]
    print(section(f"任务完成情况 · {title}（书号 {args.book}）"))
    if writer:
        print(f"作者：{writer}")
    isbn = book.get("isbn") or {}
    rt = await h.get_book_read_time(args.book, novel_id=isbn.get("novel_id"))
    read_line = f"阅读时长：{fmt_dur(rt['seconds'])}"
    if rt["total_chapters"]:
        read_line += f"（已读完 {rt['read_chapters']}/{rt['total_chapters']} 章）"
    print(read_line)
    data_rows = []
    for name, need, have, min_words in rows:
        data_rows.append([name, str(have), str(need), mark(have, need),
                          bar(have, need, 10),
                          f"{min_words} 词" if min_words else "—"])
    print(table(["项目", "已有", "要求", "状态", "进度", "字数门槛"],
                data_rows, aligns=["<", ">", ">", "^", "<", ">"]))
    missing = [name for name, need, have, _ in rows if need and have < need]
    if missing:
        print(f"\n还差：{'、'.join(missing)}")
    else:
        print("\n全部达标 ✔")
    if str(join.get("finish")) == "1":
        print("平台已标记本册完成 ✔")


async def cmd_topics(h, args):
    from pretty import section, table, truncate

    items, page_total, total = await h.get_topic_list(args.book, args.tag, args.page)
    rows = []
    for it in items:
        uid = str(it.get("user_id"))
        tid = it.get("topic_id") or it.get("id")
        skip = set((os.environ.get("HC_SKIP_UIDS") or "").replace(",", " ").split())
        who = "老师" if uid in skip else f"同学 {uid}"
        body = (it.get("topic_info") or it.get("topic") or "").replace("\n", " ")
        rows.append([tid, who, it.get("comment_cnt"), truncate(body, 60)])
    print(section(f"讨论帖列表（tag {args.tag}，第 {args.page}/{page_total} 页，"
                  f"共 {total} 条）"))
    print(table(["帖号", "作者", "回复数", "内容"], rows, aligns=[">", "<", ">", "<"]))


async def cmd_status(h, args):
    from pretty import fmt_dur, fmt_num, section, table

    info = await h.get_user_info()
    st = await h.get_read_status()
    print(section("账号状态"))
    print(table(["项目", "数值"],
                [["姓名", info.name],
                 ["学校", info.school],
                 ["学号", info.number],
                 ["累计阅读", fmt_dur(st.time)],
                 ["读完书目", f"{st.finish} / {st.novel_cnt} 本"],
                 ["章节数", f"{st.cp} 章"],
                 ["累计字数", f"{fmt_num(st.word)} 字"],
                 ["今日阅读", fmt_dur(st.today_time)],
                 ["今日排名", str(st.today_rank or "—")]],
                aligns=["<", ">"]))


async def cmd_score(h, args):
    """成绩单：老师实际打分 + 各任务完成度（平台已认账的最终口径）。"""
    from pretty import mark, ratio, section, table

    me_info = await h.get_user_info()
    uid = me_info.uid
    data = await h.get_course_score()
    infos = data.get("info") or []
    if not infos:
        print("没有成绩记录（还没加入课程或老师还没开放？）")
        return
    for book in infos:
        full = book.get("temp_dafen") or {}
        detail = book.get("detail") or {}
        print(section(f"成绩单 · {book.get('book_name')}（书号 {book.get('book_id')}）"))
        print(f"综合得分：{book.get('last_score')} / 100")
        rows = []
        for tid, d in sorted(detail.items()):
            name = d.get("name") or f"任务{tid}"
            score = d.get("last_score")
            total = d.get("total_score")
            count = d.get("count")
            if isinstance(count, dict):
                count = " ".join(f"{k} {v}" for k, v in count.items())
            rows.append([name, f"{score} / {total}", str(d.get("finish") or ""),
                         str(count if count is not None else "—")])
        print(table(["项目", "得分/满分", "完成", "数量"], rows, aligns=["<", ">", "^", "<"]))
        # 满分构成：把 task id 换成看得懂的名字，0 分的不占地方
        name_of = {tid: (d.get("name") or f"任务{tid}") for tid, d in detail.items()}
        parts = "  ".join(
            f"{name_of.get(str(k), f'任务{k}')} {v} 分"
            for k, v in sorted(full.items(), key=lambda kv: str(kv[0]))
            if str(v) not in ("", "0")
        )
        print(f"各项目满分：{parts or '—'}")
        me = None
        for s in (data.get("cls_stu") or []):
            if str(s.get("user_id")) == str(uid):
                me = s
                break
        if me is None:
            for s in (data.get("cls_stu") or []):
                me = s
                break
        gaps = []
        for det in (me or {}).get("detail") or []:
            for tid, f in (det.get("finish") or {}).items():
                if int(f.get("progress") or 0) < 100:
                    gaps.append(f"{f.get('n') or '任务' + str(tid)}（{f.get('progress')}%）")
        print(f"未完成项：{'、'.join(gaps) if gaps else '无 ✔'}")



# ---------- 写 ----------
def _report_submit(res: dict, what: str = "提交"):
    """把服务端回包翻成人话：成功/失败 + 原因。"""
    res = res or {}
    err = res.get("error")
    des = str(res.get("error_des") or "")
    if err == 0:
        data = res.get("data")
        extra = ""
        if isinstance(data, dict):
            extra = "  ".join(f"{k} {v}" for k, v in data.items()
                              if k in ("topic_id", "id", "count", "score"))
        print(f"  {what}成功 ✔ {extra}")
        return True
    hint = ""
    if err == 113:
        hint = "（触发了平台限流，稍后重试）"
    print(f"  {what}失败 ✘ 错误码 {err}{hint} {des}")
    return False


async def _submit(h, args, kind, label, need, payload_fn, resend_fn):
    ok = _check_words(payload_fn()[1], need, label)
    if args.go and not ok:
        sys.exit("字数不达标，已中止（门槛是硬性的，提交了也不计入成绩）")
    if not args.go:
        print("  未提交（演练模式）。加 --go 才真发到平台。")
        return
    res = await resend_fn()
    _report_submit(res, label)
    if res.get("error") == 113:
        print("  限流，等 20 秒重试一次…")
        await asyncio.sleep(20)
        res = await resend_fn()
        _report_submit(res, label + "（重试）")


async def cmd_reply(h, args):
    print(f"回复帖子 {args.topic_id}（书号 {args.book}）")
    await _submit(h, args, "comment", "回复", 25,
                  lambda: (None, args.text),
                  lambda: h.add_comment(topic_id=args.topic_id, comment=args.text,
                                        reply_id=args.reply_id, book_id=args.book))


async def cmd_post(h, args):
    print(f"发布内容（书号 {args.book}）")
    await _submit(h, args, "topic", "正文", 25,
                  lambda: (None, args.text),
                  lambda: h.add_topic(tag_id=args.tag, content=args.text, title=args.title,
                                      excerpt=args.excerpt, book_id=args.book))


async def cmd_zhaichao(h, args):
    print(f"提交摘抄（书号 {args.book}）")
    _check_words(args.text, 25, "摘抄见解")
    if not args.excerpt:
        sys.exit("摘抄必须带 --excerpt 原文")
    print(f"  原文长度 {len(args.excerpt)} 字")
    if not args.go:
        print("  未提交（演练模式）。加 --go 才真发到平台。")
        return
    res = await h.add_topic(tag_id="6", content=args.text, title=args.title,
                            excerpt=args.excerpt, book_id=args.book)
    _report_submit(res, "摘抄")


async def cmd_reading(h, args):
    if not os.path.isfile(args.audio):
        sys.exit(f"音频文件不存在: {args.audio}")
    size = os.path.getsize(args.audio)
    dur = round((size - 6) / 32 * 0.02, 2)
    print(f"提交朗读（书号 {args.book}）  音频 {os.path.basename(args.audio)}"
          f"  {size:,} 字节  约 {dur:.1f} 秒")
    _check_words(args.text, 50, "朗读文本")
    if not args.go:
        print("  未提交（演练模式）。加 --go 才真发到平台。")
        return
    audio_bytes = open(args.audio, "rb").read()
    res = await h.upload_reading(text=args.text, audio_bytes=audio_bytes,
                                 audio_name=os.path.basename(args.audio), book_id=args.book)
    _report_submit(res, "朗读")


def main():
    ap = argparse.ArgumentParser(description="好策做题 CLI（默认 dry_run，加 --go 真提交）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, book=True):
        if book:
            p.add_argument("--book", required=True, help="书号（menu 或 ai_task.py --books 里能看到）")
        p.add_argument("--go", action="store_true", help="真提交（不加则 dry_run）")

    p = sub.add_parser("gates", help="看任务门槛与已完成数"); common(p)
    p = sub.add_parser("topics", help="列讨论帖"); common(p)
    p.add_argument("--tag", default="0"); p.add_argument("--page", type=int, default=1)
    p = sub.add_parser("status", help="账号与阅读统计"); common(p, book=False)
    p = sub.add_parser("score", help="成绩单（老师打分 + 各任务完成度）"); common(p, book=False)
    p = sub.add_parser("reply", help="回复帖子"); common(p)
    p.add_argument("--topic-id", required=True); p.add_argument("--text", required=True)
    p.add_argument("--reply-id", default="0")
    p = sub.add_parser("post", help="发讨论帖(tag 0)或读书报告(tag 5)"); common(p)
    p.add_argument("--tag", default="0"); p.add_argument("--title", default="")
    p.add_argument("--text", required=True); p.add_argument("--excerpt", default=None)
    p = sub.add_parser("zhaichao", help="发摘抄(tag 6)"); common(p)
    p.add_argument("--title", default=""); p.add_argument("--text", required=True)
    p.add_argument("--excerpt", required=True)
    p = sub.add_parser("reading", help="朗读上传(tag 3, AMR)"); common(p)
    p.add_argument("--text", required=True); p.add_argument("--audio", required=True)

    args = ap.parse_args()
    cookie = load_cookie()

    async def run():
        h = HaoCe("cli", "unused", cookie=cookie)
        try:
            chk = await h.check_login_usable()
            if not chk.get("ok"):
                sys.exit(f"登录态无效: {chk}")
            await {"gates": cmd_gates, "topics": cmd_topics, "status": cmd_status, "score": cmd_score,
                   "reply": cmd_reply, "post": cmd_post, "zhaichao": cmd_zhaichao,
                   "reading": cmd_reading}[args.cmd](h, args)
        finally:
            await h.close()

    asyncio.run(run())


if __name__ == "__main__":
    main()
