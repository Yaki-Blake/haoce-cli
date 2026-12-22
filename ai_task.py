# -*- coding: utf-8 -*-
"""好策做题 - AI 自动生成内容 + 自动补缺。

链路：
    拉章节原文（corpus） -> LLM 生成讨论帖/回复/摘抄/读书报告/朗读文本
    -> 本地字数门槛校验 -> （可选）本地 Qwen3-TTS / edge-tts 合成 AMR 音频 -> 提交到好策

安全默认：所有子命令默认 dry-run，只生成不提交；加 --go 才真写。
key 不落盘：只从环境变量 / 外部 key 文件 / 本机 DSH 凭据文件读，不写进本目录。

字数口径（只读实测）：
    门槛单位是「词数」（上游 shorten_report.py：378 词削到 254 词才越过 250 门槛）。
    服务端存储的 word_cnt 按类型不同：tag0/5/6 记非空白字符数，tag3 记词数。
    校验统一用词数（词数达标 → 字符数必然达标，两种口径都不亏）。
"""
from __future__ import annotations

import argparse
import asyncio
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ai_client import (  # noqa: E402
    LLMClient, LLMError, LLMKeyMissing, apply_provider, describe, load_config, save_config,
)
from haoce import HaoCe  # noqa: E402
from pretty import bar, mark, section, table, truncate  # noqa: E402
from qwen_chunks import MAX_CHUNK_WEIGHT, merge_wav_bytes, split_text_for_tts  # noqa: E402
from tasks import hc_word_count, load_cookie  # noqa: E402

CACHE_DIR = os.path.join(HERE, "cache")
LOCAL_TTS_LOCK = threading.Lock()

# 不想回复的 uid（老师 / 助教 / 自己），逗号分隔；自己的 uid 会自动加进去
SKIP_UIDS_ENV = "HC_SKIP_UIDS"


def skip_uids() -> set:
    raw = (os.environ.get(SKIP_UIDS_ENV) or "").replace(",", " ").split()
    return {x for x in raw if x}


TASK_KINDS = ["topic", "reply", "excerpt", "report", "reading"]

# 中文名（输出给人看，别再抛英文 kind）
KIND_LABEL = {
    "topic": "讨论帖",
    "reply": "讨论回复",
    "excerpt": "摘抄",
    "report": "读书报告",
    "reading": "朗读",
}

# 门槛（从服务端 book 字段读，读不到用这些保守默认值；单位=词）
DEFAULT_MIN_WORDS = {
    "topic": 25,     # word_topic
    "reply": 25,     # word_comment
    "excerpt": 25,   # word_6（见解）
    "report": 250,   # word_5
    "reading": 50,   # word_3
}


def corpus_path(book_id: str) -> str:
    return os.path.join(CACHE_DIR, f"corpus_{book_id}.json")


# ---------------- 计数 ----------------
def word_count(text: str) -> int:
    """门槛口径：词数（与前端 HC.wordCount 一致）。"""
    return hc_word_count(text or "")


def char_count(text: str) -> int:
    """服务端 tag0/5/6 存储口径：非空白字符数（仅展示用）。"""
    return len([c for c in (text or "") if not c.isspace()])


# ---------------- 语料 ----------------
def clean_html(raw: str) -> str:
    """去标签 + 解 HTML 实体（&rsquo; &ldquo; 这类会污染喂给 LLM 的文本）。"""
    t = re.sub(r"<br\s*/?>", "\n", raw or "", flags=re.I)
    t = re.sub(r"</p>", "\n\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = t.replace("\u00a0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def split_paragraphs(text: str, min_words: int = 20):
    out = []
    for block in re.split(r"\n\s*\n|\n", text):
        s = re.sub(r"\s+", " ", block).strip()
        if len(s.split()) >= min_words:
            out.append(s)
    return out


async def build_corpus(h: HaoCe, book_id: str, force: bool = False) -> list:
    """拉全书章节正文，按段落切分存 cache/corpus_<book_id>.json。只读。"""

    path = corpus_path(book_id)
    if os.path.exists(path) and not force:
        with open(path, "r", encoding="utf-8") as f:
            cached = json.load(f)
        total = sum(len(c["paragraphs"]) for c in cached)
        print(f"语料缓存已有 {len(cached)} 章 / {total} 段（{os.path.basename(path)}），"
              f"要重建加 --corpus")
        return cached
    os.makedirs(CACHE_DIR, exist_ok=True)
    isbn = await h.get_book_isbn(str(book_id))
    data = await h.get_book_data(str(book_id), isbn.novel_id)
    novel_raw = data.novel.raw_data
    corpus = []
    for ch in data.chapters:
        try:
            c = await h.get_chapter_content(novel_raw_data=novel_raw, cp_id=ch.cp_id)
            # 章节正文按服务端返回的段落数组逐条拼（别直接 join，段间会粘连成一坨）
            parts = []
            for item in (c.content_list or []):
                if item.get("lg") not in (None, "", "en"):
                    continue
                t = clean_html(item.get("text") or "")
                if t.strip():
                    parts.append(t)
            text = "\n\n".join(parts) if parts else clean_html(c.content_en or c.content_cn)
            paras = split_paragraphs(text)
            corpus.append({"chapter": ch.chapter, "cp_id": ch.cp_id, "paragraphs": paras})
        except Exception as e:
            print(f"  {ch.chapter} 取正文失败：{e!r}")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(corpus, f, ensure_ascii=False, indent=1)
    print(section("章节语料"))
    rows = [[c["chapter"], len(c["paragraphs"])] for c in corpus]
    print(table(["章节", "段落数"], rows, aligns=["<", ">"]))
    print(f"合计 {sum(len(c['paragraphs']) for c in corpus)} 段，存到 {path}")
    return corpus


def pick_paragraphs(corpus: list, n: int, seed: int = 0):
    """按章节顺序均匀取 n 段原文（摘抄的原文必须真来自书里）。"""
    all_paras = [(c["chapter"], p) for c in corpus for p in c["paragraphs"]]
    if not all_paras:
        return []
    step = max(1, len(all_paras) // max(1, n))
    picked = []
    i = (seed * 3) % max(1, step)
    while len(picked) < n and i < len(all_paras):
        picked.append(all_paras[i])
        i += step
    return picked[:n]


# ---------------- 门槛/差额 ----------------
async def get_gates(h: HaoCe, book_id: str) -> dict:
    data = (await h.get_book_detail(book_id)).get("data") or {}
    book = data.get("book") or {}
    join = data.get("bookJoin") or {}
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

    isbn = book.get("isbn") or {}
    rt = await h.get_book_read_time(book_id, novel_id=isbn.get("novel_id"))

    return {
        "book_id": str(book_id),
        "book_title": book.get("book") or book_id,
        "writer": book.get("book_writer") or "",
        "read_time": rt["seconds"],
        "read_chapters": rt["read_chapters"],
        "total_chapters": rt["total_chapters"],
        "need": {
            "topic": num("user_topic"),
            "reply": num("user_comment"),
            "reading": num("tag_3_config"),
            "report": num("tag_5_config"),
            "excerpt": num("tag_6_config"),
        },
        "have": {
            "topic": cnt("topic_cnt"),
            "reply": cnt("comment_cnt"),
            "reading": cnt("tag_3_cnt"),
            "report": cnt("tag_5_cnt"),
            "excerpt": cnt("tag_6_cnt"),
        },
        "min_words": {
            "topic": num("word_topic") or DEFAULT_MIN_WORDS["topic"],
            "reply": num("word_comment") or DEFAULT_MIN_WORDS["reply"],
            "excerpt": num("word_6") or DEFAULT_MIN_WORDS["excerpt"],
            "report": num("word_5") or DEFAULT_MIN_WORDS["report"],
            "reading": num("word_3") or DEFAULT_MIN_WORDS["reading"],
        },
    }


def gap_of(ctx: dict, kind: str) -> int:
    return max(0, ctx["need"][kind] - ctx["have"][kind])


# ---------------- 提示词 ----------------
BASE_STYLE = (
    "You write for a university English reading course. Your voice is that of a thoughtful, "
    "slightly literary student who has actually read the book. Write in fluent academic English. "
    "Never use Chinese. Never use markdown headers, bullet lists, emoji, or meta commentary. "
    "Do not mention that you are an AI or that the text was generated."
)


def _ground(corpus: list, n: int, width: int = 300, seed: int = 0) -> str:
    snippets = "\n".join(f"- [{ch}] {p[:width]}" for ch, p in pick_paragraphs(corpus, n, seed))
    return snippets or "- (no passage available; rely on the book title and general knowledge)"


def prompt_topic(ctx: dict, corpus: list) -> list:
    need = ctx["min_words"]["topic"]
    return [
        {"role": "system", "content": BASE_STYLE},
        {"role": "user", "content": (
            f'Write ONE discussion post for the class reading "{ctx["book_title"]}"'
            f'{" by " + ctx["writer"] if ctx.get("writer") else ""}.\n'
            "Requirements:\n"
            f"- Title: a genuine question or claim, 8-20 words.\n"
            f"- Body: at least {need + 60} words (the platform requires at least {need} words).\n"
            "- Argue something specific that a classmate could disagree with. Use at least two "
            "concrete details from the book (characters, events, images), not generic praise.\n"
            "- End with a real question for the discussion board.\n"
            "- Output exactly two blocks: first line `TITLE: ...`, then a blank line, then the body.\n\n"
            "Passages from the book for grounding (do not quote them word for word):\n"
            + _ground(corpus, 4))},
    ]


def prompt_reply(ctx: dict, corpus: list, target: dict) -> list:
    need = ctx["min_words"]["reply"]
    return [
        {"role": "system", "content": BASE_STYLE},
        {"role": "user", "content": (
            f'Write a reply to a classmate discussion post about "{ctx["book_title"]}".\n\n'
            f'{target_context(target)}\n\n'
            "Requirements:\n"
            f"- At least {need + 40} words (platform minimum {need} words).\n"
            "- Respond to their actual point first, then add one thing they missed or push back "
            "gently. Be specific: name characters, scenes, images.\n"
            "- No formulaic praise ('I agree with you because...'), no empty transitions.\n"
            "- Output only the reply body, nothing else.\n\n"
            "Grounding passages:\n" + _ground(corpus, 3, 250))},
    ]


def prompt_excerpt(ctx: dict, chapter: str, original: str) -> list:
    need = ctx["min_words"]["excerpt"]
    return [
        {"role": "system", "content": BASE_STYLE},
        {"role": "user", "content": (
            f'The student copied this passage from "{ctx["book_title"]}" (chapter {chapter}):\n\n'
            f'"""{original}"""\n\n'
            "Write the student's own commentary on this passage (a 摘抄见解 in English, at least "
            f"{need + 60} words; platform minimum {need} words).\n"
            "- Do not retell the passage; interpret it.\n"
            "- Say what the passage reveals about a character, a theme, or the author's technique, "
            "and why it matters to the whole book.\n"
            "- Mention the passage by something inside it (a phrase, an image), so the teacher can "
            "match it to the original.\n"
            "- Output only the commentary, nothing else.")},
    ]


def prompt_report(ctx: dict, corpus: list) -> list:
    need = ctx["min_words"]["report"]
    return [
        {"role": "system", "content": BASE_STYLE},
        {"role": "user", "content": (
            f'Write a reading report on "{ctx["book_title"]}"'
            f'{" by " + ctx["writer"] if ctx.get("writer") else ""}.\n\n'
            "Requirements:\n"
            f"- At least {need + 200} words (platform minimum {need} words).\n"
            "- Structure: what the book is about, the parts that worked on you, how the form "
            "(two narrators, the reversal of the love story) shapes the meaning, and what you "
            "would argue with the author about.\n"
            "- Use at least three specific details from the book, spread across different parts.\n"
            "- Sound like a student who read it carefully, not a summary generator.\n"
            "- Output only the report, with a short title on the first line prefixed by `TITLE: `.\n\n"
            "Grounding passages:\n" + _ground(corpus, 8))},
    ]


def prompt_reading(ctx: dict, chapter: str, original: str) -> list:
    need = ctx["min_words"]["reading"]
    return [
        {"role": "system", "content": BASE_STYLE},
        {"role": "user", "content": (
            f'Prepare a spoken reading (朗读) for the class book "{ctx["book_title"]}", '
            f"chapter {chapter}.\n\n"
            f"Use this passage as the anchor:\n\"\"\"{original}\"\"\"\n\n"
            "Requirements:\n"
            f"- At least {need + 60} words (platform minimum {need} words).\n"
            "- Write it to be read aloud: clear sentences, no headings, no stage directions, "
            "no markdown.\n"
            "- Open with your own short remark about the passage, then read the passage "
            "cleanly (you may add one or two sentences of your own reaction at the end).\n"
            "- Output only the text to be spoken.")},
    ]


# ---------------- 解析 ----------------
def parse_title_body(text: str):
    t = (text or "").strip()
    m = re.match(r"^\s*TITLE\s*[:：]\s*(.+)$", t, flags=re.M)
    title = ""
    if m:
        title = m.group(1).strip()
        t = t[:m.start()] + t[m.end():]
        t = re.sub(r"^\s*[-—=]{3,}\s*", "", t)
    t = t.strip()
    return title, t


# ---------------- 朗读：TTS -> AMR-NB ----------------
def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _tts_cfg() -> tuple:
    """返回 (backend, cosyvoice_url)。backend = qwen | cosyvoice | edge。"""
    try:
        cfg = load_config()
    except Exception:
        cfg = {}
    backend = (cfg.get("tts_backend") or "qwen").lower()
    url = cfg.get("cosyvoice_url") or "http://127.0.0.1:8001/tts"
    return backend, url


def _local_tts_base(url: str) -> str:
    base = (url or "").strip().rstrip("/")
    return base[:-4] if base.endswith("/tts") else base


def _local_tts_health(cfg: dict) -> bool:
    try:
        with urlopen(_local_tts_base(cfg.get("cosyvoice_url") or "") + "/health",
                     timeout=2) as resp:
            payload = json.loads(resp.read(4096).decode("utf-8", "replace"))
        return bool(payload.get("ok")) and payload.get("backend") == "qwen3-tts"
    except Exception:
        return False


def _spawn_local_tts(cfg: dict) -> None:
    python = (cfg.get("cosyvoice_python") or "").strip()
    server = (cfg.get("cosyvoice_server") or "").strip()
    for label, path in (("Python", python), ("服务脚本", server)):
        if not path or not os.path.isfile(path):
            raise RuntimeError(f"找不到本地 Qwen3-TTS {label}：{path or '(空)'}")
    try:
        port = urlsplit(_local_tts_base(cfg.get("cosyvoice_url") or "")).port or 8001
    except ValueError:
        port = 8001
    log_path = os.path.join(tempfile.gettempdir(), "haoce_qwen_tts_server.log")
    env = dict(os.environ)
    with open(log_path, "a", encoding="utf-8", errors="replace") as handle:
        handle.write("\n===== %s 好策拉起 Qwen3-TTS 服务 =====\n"
                     % time.strftime("%Y-%m-%d %H:%M:%S"))
        handle.flush()
        flags = 0x08000000 if os.name == "nt" else 0
        proc = subprocess.Popen(
            [python, "-u", server, "--port", str(port)],
            cwd=os.path.dirname(server), env=env, stdin=subprocess.DEVNULL,
            stdout=handle, stderr=subprocess.STDOUT, creationflags=flags,
            close_fds=True,
        )
    print("    正在加载本地 Qwen3-TTS 模型（首次约 20–90 秒，请稍候）…")
    started = time.time()
    while time.time() - started < 240:
        if _local_tts_health(cfg):
            print("    Qwen3-TTS 服务就绪（%.0f 秒）" % (time.time() - started))
            return
        if proc.poll() is not None:
            raise RuntimeError(
                "Qwen3-TTS 服务启动失败（退出码 %s），详见日志 %s"
                % (proc.returncode, log_path))
        time.sleep(2)
    raise RuntimeError("Qwen3-TTS 服务启动超时（240 秒），详见日志 %s" % log_path)


def _ensure_local_tts() -> None:
    with LOCAL_TTS_LOCK:
        cfg = load_config()
        if _local_tts_health(cfg):
            return
        if not cfg.get("cosyvoice_autostart", True):
            raise RuntimeError(
                "本地 Qwen3-TTS 服务未启动：%s（可在 ai_config.json 打开 cosyvoice_autostart）"
                % _local_tts_base(cfg.get("cosyvoice_url") or ""))
        _spawn_local_tts(cfg)


async def synth_wav_cosyvoice(text: str) -> bytes:
    """本地 Qwen3-TTS：按句切成约 10 秒小段逐段带底噪合成，再在本地拼成一条 WAV。"""
    import aiohttp
    _, url = _tts_cfg()
    cfg = load_config()
    from tts_config import resolve_tts_key
    tts_key, _ = resolve_tts_key(cfg)
    headers = {"Authorization": f"Bearer {tts_key}"} if tts_key else {}
    await asyncio.to_thread(_ensure_local_tts)
    chunks = split_text_for_tts(text)
    if not chunks:
        raise RuntimeError("没有可合成的文本")
    base = {}
    pv = (cfg.get("cosyvoice_prompt_wav") or "").strip()
    pt = (cfg.get("cosyvoice_prompt_text") or "").strip()
    if pv:
        base["prompt_wav"] = pv
    if pt:
        base["prompt_text"] = pt
    if len(chunks) > 1:
        print(f"    Qwen 分段合成：{len(chunks)} 段，约 10 秒/段，完成后本地合并")
    timeout = aiohttp.ClientTimeout(total=600, sock_read=600)
    parts = []
    async with aiohttp.ClientSession(timeout=timeout) as sess:
        for index, chunk in enumerate(chunks, 1):
            try:
                async with sess.post(url, json={"text": chunk, "max_chars": MAX_CHUNK_WEIGHT, **base},
                                     headers=headers) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        key_hint = "（key 无效或未设置，菜单 9 可重设语音合成 key）" if resp.status in (401, 403) else ""
                        raise RuntimeError(f"TTS /tts 返回 {resp.status}{key_hint}: {body[:200]}")
                    parts.append(await resp.read())
            except aiohttp.ClientError as e:
                raise RuntimeError(
                    f"连不上本地 Qwen3-TTS（{url}）：{e!r}。"
                    "请确认显存空闲，或手动运行 qwen_tts_server.py --port 8001")
            if len(chunks) > 1:
                print(f"      [{index}/{len(chunks)}] 已合成 {len(chunk)} 字符")
    return merge_wav_bytes(parts)


async def synth_mp3_edge(text: str, voice: str) -> bytes:
    """（可选回退）edge-tts 在线合成 mp3。"""
    import edge_tts
    communicate = edge_tts.Communicate(text, voice)
    buf = io.BytesIO()
    await communicate.save(buf)
    return buf.getvalue()


async def tts_to_amr(text: str, out_amr: str, voice: str = "en-US-AriaNeural") -> str:
    """文字 -> 音频 -> AMR-NB（好策朗读只收 amr）。

    默认走本地 Qwen3-TTS（音色复刻、离线）；ai_config.json 里
    "tts_backend": "edge" 可切回微软在线语音。
    """
    os.makedirs(os.path.dirname(out_amr), exist_ok=True)
    backend, _ = _tts_cfg()
    if backend == "edge":
        raw = await synth_mp3_edge(text, voice)
        ext = ".mp3"
    else:
        raw = await synth_wav_cosyvoice(text)
        ext = ".wav"
    src = os.path.splitext(out_amr)[0] + ext
    with open(src, "wb") as f:
        f.write(raw)
    cmd = [_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", src,
           "-ar", "8000", "-ac", "1", "-c:a", "libopencore_amrnb", "-b:a", "12.2k", out_amr]
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    _, err = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 转 AMR 失败：{err.decode('utf-8', 'ignore')[:300]}")
    return out_amr


def amr_duration(size: int) -> float:
    return round((size - 6) / 32 * 0.02, 2)


# ---------------- 回复目标 ----------------
async def pick_reply_targets(h: HaoCe, book_id: str, limit: int = 24, max_pages: int = 8):
    """挑可回复的同学帖子（排除老师帖和自己；正文要清洗过才喂 LLM）。

    注意：有的同学把标题写成一个单词（如 'choices'），标题没信息量，
    所以给 LLM 的上下文要带正文首句。
    """
    out = []
    seen = set()
    page = 1
    skip = skip_uids()
    try:                                   # 自己的帖不重复回
        me = await h.get_user_info()
        if getattr(me, "uid", None):
            skip.add(str(me.uid))
    except Exception:
        pass
    while page <= max_pages and len(out) < limit:
        try:
            items, page_total, _ = await h.get_topic_list(str(book_id), "0", page)
        except Exception as e:
            print(f"  取第 {page} 页讨论帖失败：{e!r}")
            break
        if not items:
            break
        for it in items:
            tid = str(it.get("topic_id") or "")
            uid = str(it.get("user_id") or "")
            if not tid or tid in seen:
                continue
            if uid in skip:                        # 老师帖不回，自己的不重复
                continue
            body = clean_html(it.get("topic_info") or "")
            title = clean_html(it.get("topic") or "")
            if not body.strip():
                continue
            seen.add(tid)
            out.append({"topic_id": tid, "title": title, "body": body,
                        "comment_cnt": it.get("comment_cnt")})
            if len(out) >= limit:
                break
        if page >= (page_total or page):
            break
        page += 1
    return out


def target_context(t: dict) -> str:
    """给 LLM 看的目标帖上下文：标题 + 正文首段（标题可能是无信息量的单词）。"""
    title = (t.get("title") or "").strip()
    body = (t.get("body") or "").strip()
    head = body[:400]
    if title and title.lower() not in body.lower()[:200]:
        return f'Their title: {title}\nTheir post: {head}'
    return f'Their post: {head}'


# ---------------- 生成 ----------------
async def _ask(llm: LLMClient, messages: list, min_words: int, kind: str, tries: int = 2) -> str:
    """生成一段文本；不够长就让它自己扩写（最多 tries 次）。"""

    label = KIND_LABEL.get(kind, kind)
    text = ""
    for i in range(tries):
        text = await llm.chat(messages)
        wc = word_count(text)
        if wc >= min_words:
            return text
        print(f"  {label}第 {i + 1} 版只有 {wc} 词（门槛 {min_words} 词）"
              f"{mark(wc, min_words)}，让模型改长")
        if i + 1 < tries:
            messages = messages + [
                {"role": "assistant", "content": text[:2000]},
                {"role": "user", "content": (
                    f"That is too short. Rewrite it so it is at least {min_words + 40} words, "
                    "keeping the same content and the same output format. Output only the "
                    "rewritten text.")},
            ]
    return text


async def gen_items(llm: LLMClient, h: HaoCe, ctx: dict, corpus: list, kinds: list, want: int):
    """按缺口生成内容，返回 items 列表（不提交）。"""
    items = []
    book_id = ctx["book_id"]

    if "topic" in kinds:
        n = gap_of(ctx, "topic")
        for _ in range(want):
            title, body = parse_title_body(
                await _ask(llm, prompt_topic(ctx, corpus), ctx["min_words"]["topic"], "topic"))
            items.append({"kind": "topic", "title": title, "text": body,
                          "min_words": ctx["min_words"]["topic"]})

    if "reply" in kinds:
        n = gap_of(ctx, "reply")
        if want:
            targets = await pick_reply_targets(h, book_id, limit=want)
            print(f"  可回的同学帖 {len(targets)} 条（还差 {n} 条回复，本次生成 {want} 条）")
            if not targets:
                print(f"  《{ctx['book_title']}》暂时没有同学发帖，没法回，先跳过这一项")
            for t in targets[:want]:
                body = await _ask(llm, prompt_reply(ctx, corpus, t),
                                  ctx["min_words"]["reply"], "reply")
                items.append({"kind": "reply", "topic_id": t["topic_id"], "text": body,
                              "min_words": ctx["min_words"]["reply"],
                              "reply_to": (t.get("title") or t["body"][:60])[:60]
                                          or f"topic {t['topic_id']}"})

    if "excerpt" in kinds:
        n = gap_of(ctx, "excerpt")
        picked = pick_paragraphs(corpus, want)
        for ch, para in picked:
            insight = await _ask(llm, prompt_excerpt(ctx, ch, para),
                                 ctx["min_words"]["excerpt"], "excerpt")
            items.append({"kind": "excerpt", "chapter": ch, "text": insight, "excerpt": para,
                          "min_words": ctx["min_words"]["excerpt"]})

    if "report" in kinds:
        n = gap_of(ctx, "report")
        for _ in range(want):
            title, body = parse_title_body(
                await _ask(llm, prompt_report(ctx, corpus), ctx["min_words"]["report"], "report"))
            items.append({"kind": "report", "title": title, "text": body,
                          "min_words": ctx["min_words"]["report"]})

    if "reading" in kinds:
        n = gap_of(ctx, "reading")
        picked = pick_paragraphs(corpus, want, seed=1)
        for ch, para in picked:
            text = await _ask(llm, prompt_reading(ctx, ch, para),
                              ctx["min_words"]["reading"], "reading")
            items.append({"kind": "reading", "chapter": ch, "text": text, "anchor": para[:120],
                          "min_words": ctx["min_words"]["reading"]})

    return items


# ---------------- 提交 ----------------
async def submit_items(h: HaoCe, items: list, book_id: str, go: bool, out_dir: str):

    results = []
    if not items:
        print("没有要提交的内容。")
        return results
    print(section("生成结果" + ("（演练：未提交）" if not go else "（真提交）")))
    for idx, it in enumerate(items, 1):
        kind = it["kind"]
        need = it.get("min_words") or DEFAULT_MIN_WORDS.get(kind, 25)
        wc = word_count(it["text"])
        cc = char_count(it["text"])
        label = KIND_LABEL.get(kind, kind)
        extra = ""
        if kind == "excerpt":
            extra = f"原文《{truncate(it.get('chapter', ''), 18)}》"
        elif kind == "reply":
            extra = f"回帖「{truncate(it.get('reply_to', ''), 26)}」"
        elif kind == "reading":
            extra = f"章节《{truncate(it.get('chapter', ''), 18)}》"
        else:
            extra = f"标题「{truncate(it.get('title', ''), 26)}」"
        rec = {"kind": kind, "ok": None, "word_count": wc, "char_count": cc,
               "dry_run": not go}
        print(f"\n{idx}. {label}  {wc} 词 / {cc} 字  门槛 {need} 词 {mark(wc, need)}")
        print(f"   {extra}")
        print(f"   {truncate(it['text'].replace(chr(10), ' '), 96)}")
        results.append(rec)
        if wc < need:
            rec.update({"ok": False, "reason": "字数不足"})
            print("   ✘ 字数不够，跳过提交")

    if not go:
        print("\n以上内容一个字都没发到平台。加 --go 才真提交。")
        return results
    print(section("提交结果"))
    for idx, it in enumerate(items, 1):
        kind = it["kind"]
        need = it.get("min_words") or DEFAULT_MIN_WORDS.get(kind, 25)
        wc = word_count(it["text"])
        cc = char_count(it["text"])
        label = KIND_LABEL.get(kind, kind)
        if wc < need:
            continue
        try:
            res = await _post_one(h, it, book_id, out_dir, idx)
            if (res or {}).get("error") == 113:
                await asyncio.sleep(20)
                res = await _post_one(h, it, book_id, out_dir, idx)
            err = (res or {}).get("error")
            ok = err == 0
            note = ""
            if kind == "reading" and res.get("_amr"):
                note = f"  音频 {res['_amr']['duration_sec']:.1f} 秒"
            print(f"  {idx}. {label}  {wc} 词  " + ("成功 ✔" if ok else f"失败 ✘ 错误码 {err}")
                  + f" {(res or {}).get('error_des', '')}{note}")
            results[idx - 1].update({"ok": ok, "dry_run": False, "res": res})
            await asyncio.sleep(6)   # 写请求间隔，避免限流
        except Exception as e:
            print(f"  {idx}. {label}  异常 ✘ {e!r}")
            results[idx - 1].update({"ok": False, "dry_run": False, "reason": repr(e)})
    return results


async def _post_one(h: HaoCe, it: dict, book_id: str, out_dir: str, idx: int) -> dict:
    kind = it["kind"]
    if kind == "topic":
        return await h.add_topic(tag_id="0", content=it["text"], title=it.get("title", ""),
                                 book_id=book_id)
    if kind == "reply":
        return await h.add_comment(topic_id=it["topic_id"], comment=it["text"],
                                  reply_id="0", book_id=book_id)
    if kind == "excerpt":
        # 摘抄：title 留空由服务端按见解首句生成；原文走 topic_info_yanwen
        return await h.add_topic(tag_id="6", content=it["text"], title="",
                                 excerpt=it["excerpt"], book_id=book_id)
    if kind == "report":
        return await h.add_topic(tag_id="5", content=it["text"], title=it.get("title", ""),
                                 book_id=book_id)
    if kind == "reading":
        amr = os.path.join(out_dir, f"reading_{idx:02d}.amr")
        await tts_to_amr(it["text"], amr)
        size = os.path.getsize(amr)
        audio = open(amr, "rb").read()
        res = await h.upload_reading(text=it["text"], audio_bytes=audio,
                                     audio_name=os.path.basename(amr), book_id=book_id)
        res = dict(res or {})
        res["_amr"] = {"path": amr, "size": size, "duration_sec": amr_duration(size)}
        return res
    return {"error": -1, "error_des": "未知任务类型"}


# ---------------- 书目缺口一览 ----------------
async def list_books_with_gaps(h: HaoCe):
    """列我书架上的书 + 我的真实缺口。

    注意：不能用 get_course_score().books 的 tag_*_cnt —— 那是全课程累计数
    （如哈利波特朗读 4842），不是"我"的完成数，会把在读书误判成已达标。
    个人真实完成数在 get_book_detail() 的 bookJoin 里，由 get_gates 统一封装。
    """
    books = await h.get_books()
    rows = []
    total = 0
    for idx, ub in enumerate(books, 1):
        bid = str(ub.book_id)
        try:
            g = await get_gates(h, bid)
        except Exception as e:
            print(f"  {bid} 取门槛失败：{e!r}")
            continue
        total += 1
        need = g["need"]
        have = g["have"]
        pairs = [
            ("讨论帖", need["topic"], have["topic"]),
            ("讨论回复", need["reply"], have["reply"]),
            ("朗读", need["reading"], have["reading"]),
            ("读书报告", need["report"], have["report"]),
            ("摘抄", need["excerpt"], have["excerpt"]),
        ]
        miss = [(k, n, hv) for k, n, hv in pairs if hv < n]
        cells = ["—" if hv >= n else f"{hv}/{n} ✘" for _, n, hv in pairs]
        total_need = sum(n for _, n, _ in miss)
        total_have = sum(hv for _, _, hv in miss)
        rows.append([bid, truncate(g["book_title"] or "", 80)] + cells
                    + [f"{total_have}/{total_need}"])

    print(section(f"我的书架 · 还没做完的书（共 {total} 本，其中 {len(rows)} 本有缺口）"))
    if not rows:
        print("书架上的书全部达标 ✔")
        return
    print(table(["书号", "书名", "讨论帖", "讨论回复", "朗读", "读书报告", "摘抄", "合计"],
                rows, aligns=[">", "<", ">", ">", ">", ">", ">", ">"]))

# ---------------- 主流程 ----------------
async def main():
    ap = argparse.ArgumentParser(description="好策 AI 做题（默认 dry-run，加 --go 才提交）")
    ap.add_argument("--book", default=None, help="书号（--books 可列全部）")
    ap.add_argument("--kind", default="all",
                    help=f"要生成的任务，逗号分隔：{','.join(TASK_KINDS)} 或 all")
    ap.add_argument("--count", type=int, default=3, help="每种任务生成几条（按输入数，不受缺口限制）")
    ap.add_argument("--go", action="store_true", help="真提交（不加只生成不提交）")
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--provider", default=None, help="覆盖 ai_config.json 的 provider")
    ap.add_argument("--model", default=None, help="覆盖模型名")
    ap.add_argument("--route", choices=["daily", "dalit"], default=None,
                    help="Magpie 路由组：daily=每日更新 group/group-4，dalit=达利特 group/group")
    ap.add_argument("--corpus", action="store_true", help="只重建语料缓存")
    ap.add_argument("--books", action="store_true", help="列出课程里还有缺口的书")
    ap.add_argument("--show-config", action="store_true", help="打印当前 LLM 配置")
    ap.add_argument("--set-config", action="store_true", help="交互式设置供应商 / 模型 / 地址 / key")
    ap.add_argument("--test", action="store_true", help="测试 LLM 接口是否通（发一句话试）")
    args = ap.parse_args()

    cfg = load_config()
    if args.provider or args.model:
        # 命令行覆盖供应商时，必须清掉配置文件里上一家的 base_url/path/model，
        # 否则 --provider ollama 仍会打到原来那家的地址（表现为 401 / 一题没做）。
        cfg = apply_provider(cfg, args.provider or (cfg.get("provider") or "deepseek"),
                             args.model)
    if args.route:
        if (cfg.get("provider") or "").lower() != "magpie":
            cfg = apply_provider(cfg, "magpie")
        from ai_client import MAGPIE_ROUTES
        cfg["model"] = MAGPIE_ROUTES[args.route][0]

    if args.set_config:
        from ai_client import edit_config_interactive
        edit_config_interactive(cfg)
        return

    if args.test:
        print(section("测试 LLM 接口"))
        print(describe(cfg))
        try:
            llm = LLMClient(cfg)
        except LLMKeyMissing as e:
            sys.exit(str(e))
        try:
            text = await llm.chat([{"role": "user", "content": "Reply with exactly: OK"}],
                                  temperature=0, max_tokens=32)
            print(f"接口可用 ✔ 返回：{text[:80]}")
        except LLMError as e:
            print(f"接口不通 ✘ {e}")
            sys.exit(1)
        finally:
            await llm.close()
        return

    if args.show_config:
        print(section("LLM 配置"))
        print(describe(cfg))
        print(f"配置文件：{os.path.join(HERE, 'ai_config.json')}")
        return

    cookie = load_cookie()
    h = HaoCe("cli", "unused", cookie=cookie)
    llm = None
    try:
        chk = await h.check_login_usable()
        if not chk.get("ok"):
            sys.exit(f"登录态无效: {chk}")
        print(f"登录: {chk.get('detail')}")

        if args.books:
            await list_books_with_gaps(h)
            return

        if not args.book:
            sys.exit("缺 --book 书号。先跑 python ai_task.py --books 看有哪些书要补")

        if args.corpus:
            await build_corpus(h, str(args.book), force=True)
            return

        ctx = await get_gates(h, str(args.book))
        print(section(f"目标：{ctx['book_title']}（书号 {ctx['book_id']}）"))
        rows = []
        for k in TASK_KINDS:
            need, have = ctx["need"][k], ctx["have"][k]
            rows.append([KIND_LABEL[k], str(have), str(need), mark(have, need),
                         bar(have, need, 10), f"{ctx['min_words'][k]} 词"])
        print(table(["任务", "已有", "要求", "状态", "进度", "字数门槛"],
                    rows, aligns=["<", ">", ">", "^", "<", ">"]))

        corpus = await build_corpus(h, str(args.book))
        if not corpus:
            sys.exit("语料为空，无法生成（先跑 --corpus 看看原因）")

        kinds = TASK_KINDS if args.kind == "all" else [k.strip() for k in args.kind.split(",")]
        for k in kinds:
            if k not in TASK_KINDS:
                sys.exit(f"未知任务类型: {k}")

        try:
            llm = LLMClient(cfg)
        except LLMKeyMissing as e:
            sys.exit(str(e))
        print(f"LLM：{describe(cfg)}")

        try:
            items = await gen_items(llm, h, ctx, corpus, kinds, args.count)
        except LLMError as e:
            print(f"\n生成失败：{e}")
            print("先在菜单 8 测一下接口；本机 Ollama 要先启动。")
            sys.exit(1)
        os.makedirs(args.out, exist_ok=True)
        plan_path = os.path.join(args.out, f"plan_{ctx['book_id']}.json")
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump({"book": ctx["book_id"], "book_title": ctx["book_title"],
                       "generated_at": time_stamp(),
                       "gates": ctx, "items": items},
                      f, ensure_ascii=False, indent=2)
        print(f"\n已生成 {len(items)} 条内容，明细存到 {os.path.basename(plan_path)}")

        results = await submit_items(h, items, str(args.book), args.go, args.out)
        with open(os.path.join(args.out, f"result_{ctx['book_id']}.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        if args.go:
            ok = sum(1 for r in results if r.get("ok"))
            print(f"\n提交完成：成功 {ok}/{len(items)} 条")
            print("复核：python tasks.py gates --book %s   或   python tasks.py score" % ctx["book_id"])
    finally:
        if llm:
            await llm.close()
        await h.close()


def time_stamp() -> str:
    import datetime
    return datetime.datetime.now().isoformat(timespec="seconds")


if __name__ == "__main__":
    asyncio.run(main())
