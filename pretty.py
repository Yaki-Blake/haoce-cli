# -*- coding: utf-8 -*-
"""人话输出层：把服务端原始字段翻成规整的表格。

为什么要单独一层：
    服务端返回的是 dict / 字段名（topic_cnt、tag_3_config、dtime…），
    直接 print 出来是给开发机看的。这里统一做成对齐的表格 + 中文标签，
    人扫一眼就知道「还差多少、哪项没达标」，不用自己心算。

约定：
    - 表格列宽按显示宽度算（中文算 2 格），所以在 Windows 终端里是对齐的。
    - 所有时长统一成人话（11 小时 15 分），秒只在需要精确时留。
    - 计数统一写成 3/2 这种「已有/要求」形式，达标就标 ✔。
"""
from __future__ import annotations

import unicodedata

# 任务类型 → 中文名（到处复用，别各写各的）
TASK_LABEL = {
    "topic": "讨论帖",
    "reply": "讨论回复",
    "reading": "朗读",
    "report": "读书报告",
    "excerpt": "摘抄",
    "comment": "讨论回复",
    "langdu": "朗读",
}

# 好策 tag_id → 任务类型
TAG_KIND = {"0": "topic", "3": "reading", "5": "report", "6": "excerpt"}

DIVIDER = "─" * 64


def dwidth(text: str) -> int:
    """显示宽度：中文/全角算 2 格。"""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in str(text))


def pad(text: str, width: int, align: str = "<") -> str:
    text = "" if text is None else str(text)
    fill = " " * max(0, width - dwidth(text))
    if align == ">":
        return fill + text
    if align == "^":
        left = len(fill) // 2
        return " " * left + text + " " * (len(fill) - left)
    return text + fill


def table(headers, rows, aligns=None, gap: str = "  ") -> str:
    """对齐表格。headers 是标题行，rows 是数据行（二维列表）。

    表头永远左对齐（数字列的表头右对齐看着别扭），数据列按 aligns 对齐。
    """
    cols = len(headers)
    if aligns is None:
        aligns = ["<"] * cols
    widths = [dwidth(h) for h in headers]
    for r in rows:
        for i in range(cols):
            widths[i] = max(widths[i], dwidth(r[i]) if i < len(r) else 0)
    out = [gap.join(pad(headers[i], widths[i]) for i in range(cols)).rstrip()]
    out.append(gap.join("─" * widths[i] for i in range(cols)))
    for r in rows:
        cells = [pad(r[i] if i < len(r) else "", widths[i], aligns[i]) for i in range(cols)]
        out.append(gap.join(cells).rstrip())
    return "\n".join(out)


def section(title: str) -> str:
    """小节标题 + 分隔线。"""
    return f"\n{title}\n{DIVIDER}"


def fmt_dur(seconds, with_seconds: bool = False) -> str:
    """秒 → 人话。40510 → 11 小时 15 分；with_seconds=True 才带秒。"""
    try:
        sec = int(seconds or 0)
    except (TypeError, ValueError):
        return "—"
    if sec <= 0:
        return "0 分钟"
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    if h:
        out = f"{h} 小时 {m} 分"
        if with_seconds and s:
            out += f" {s} 秒"
        return out
    if m:
        out = f"{m} 分钟"
        if with_seconds and s:
            out += f" {s} 秒"
        return out
    return f"{s} 秒"


def fmt_num(value) -> str:
    """12345 → 12,345"""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def ratio(have, need) -> str:
    """3/2 这种；需求为 0 时只显示已有。"""
    try:
        h, n = int(have or 0), int(need or 0)
    except (TypeError, ValueError):
        return str(have)
    return f"{h}/{n}" if n else str(h)


def bar(have, need, width: int = 12) -> str:
    """进度条。need<=0 时返回空串；超额按满格算。"""
    try:
        h, n = int(have or 0), int(need or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    filled = min(width, int(round(width * h / n)))
    return "█" * filled + "░" * (width - filled)


def mark(have, need) -> str:
    """达标标记：✔ / ✘ / 空（无要求）。"""
    try:
        h, n = int(have or 0), int(need or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return "—"
    return "✔" if h >= n else "✘"


def pct(done, total) -> str:
    try:
        d, t = int(done or 0), int(total or 0)
    except (TypeError, ValueError):
        return "—"
    if t <= 0:
        return "—"
    return f"{int(round(d * 100 / t))}%"


def truncate(text: str, width: int) -> str:
    """按显示宽度截断（中文算 2 格），超出加省略号。"""
    text = "" if text is None else str(text)
    if dwidth(text) <= width:
        return text
    out = ""
    used = 0
    for ch in text:
        w = dwidth(ch)
        if used + w > width - 1:
            break
        out += ch
        used += w
    return out + "…"
