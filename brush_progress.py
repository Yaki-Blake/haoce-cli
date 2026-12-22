# -*- coding: utf-8 -*-
"""好策阅读进度挂机：进度 + 时长一起涨，约 --minutes 分钟把一本书刷到 100%。

进度驱动机制（2026-12-08 实测）：progress 由上报的 page/page_count 决定，
last = round(page / page_count * 10000)，progress 取历史最大值（单调不倒退）。
所以把 page 从 1 逐步推到 page_count，进度就平滑涨到 100%；dtime 同步累加，
阅读时长一起涨。跟 brush_time.py 相互独立，可分别挂机。

默认 dry-run 只打印计划；--write 才真上报。
    python brush_progress.py --book 31907 --minutes 120 --write
"""
import os
import sys
import time
import argparse
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brush_time as bt


def read_view(s, novel_id):
    """返回 getView 的 vList：{cp_id: 原始记录}，含 progress / dtime。"""
    r = s.post(bt.BASE + f"/book/novel/getView/{novel_id}",
               data=bt.mb("readerFull"), headers=bt.HDR_BASE, timeout=20).json()
    out = {}
    for _, x in (r.get("data", {}).get("vList") or {}).items():
        out[str(x.get("cp_id"))] = x
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", required=True, help="书号")
    ap.add_argument("--minutes", type=int, default=120, help="总挂机时长(分钟)，默认120=2小时")
    ap.add_argument("--page-count", type=int, default=20, help="每章页数，默认20")
    ap.add_argument("--steps", type=int, default=10, help="每章分几档推进度，默认10")
    ap.add_argument("--write", action="store_true", help="真的上报；不加只干跑")
    args = ap.parse_args()

    s = requests.Session()
    bt.login_or_reuse(s)
    novel_id, chapters, dtime_map, before, mslad, mslad2 = bt.fetch_book(s, args.book)
    ch_map = {str(c["cp_id"]): c for c in chapters}
    view = read_view(s, novel_id)

    pc = args.page_count
    # 关键：遍历 listV2 全部章节，而不只是 getView 里有记录的章。
    # 没读过的章不在 vList 里，progress=0，也要刷；首个包会自动建记录。
    todo = []
    for ch in chapters:
        cp = str(ch["cp_id"])
        v = view.get(cp, {})
        prog = int(v.get("progress") or 0)
        if prog >= 10000:
            continue
        todo.append((cp, ch, int(v.get("dtime") or 0), prog))

    print(f"book {args.book} listV2 {len(chapters)}章 / 有记录 {len(view)}章，累计 {before}s")
    print(f"待刷进度 {len(todo)} 章（progress<10000）")
    if not todo:
        print("这本书所有章节进度已满，无需刷。")
        return

    total_sleep = args.minutes * 60
    n_packet = len(todo) * args.steps
    per = max(1, min(300, total_sleep // n_packet))  # 单页>300s 平台不计
    print(f"计划 {n_packet} 个包，每包 sleep {per}s（≈{per/60:.1f}分），"
          f"总计约 {n_packet*per/60:.0f} 分钟")
    print("模式=" + ("WRITE" if args.write else "DRY-RUN"))

    start = mslad2
    gained = 0
    fails = 0
    for cp, ch, base_dtime, prog0 in todo:
        print(f"-- cp={cp} 起始进度 {prog0/100:.0f}% --", flush=True)
        for i in range(1, args.steps + 1):
            page = max(1, min(pc, round(pc * i / args.steps)))
            dcur = base_dtime + per
            if not args.write:
                print(f"   [dry] cp={cp} page={page}/{pc} dtime={dcur} +{per}s")
                base_dtime = dcur
                continue
            time.sleep(per)
            res = bt.report(s, novel_id, ch, cp, dcur, per, page, pc,
                            args.book, mslad, mslad2, start, True)
            st = res.get("data", {}).get("start_time")
            if st:
                start = st
            err = res.get("error")
            msg = (res.get("redirect") or {}).get("msg")
            if err not in (0, None) or msg:
                print(f"   !! cp={cp} error={err} {msg}", flush=True)
                if err == 113:
                    print("      限流，退避 20s 后重试本章", flush=True)
                    time.sleep(20)
                    continue
                fails += 1
                if fails >= 3:
                    print("累计 3 次被拒，停止（别硬刷）", flush=True)
                    return
                continue
            fails = 0
            base_dtime = dcur
            gained += per
            print(f"   [{i}/{args.steps}] cp={cp} page={page}/{pc} "
                  f"→ 累计 {dcur}s", flush=True)
        if args.write:
            v = read_view(s, novel_id).get(cp, {})
            print(f"   cp={cp} 进度回读 {v.get('progress')}% ✔", flush=True)

    if args.write:
        v = read_view(s, novel_id)
        done = sum(1 for cp, _ in v.items() if int(_.get("progress") or 0) >= 10000)
        print(f"\n结束：共挂 {gained/60:.0f} 分钟，"
              f"已读满 {done}/{len(v)} 章。", flush=True)


if __name__ == "__main__":
    main()