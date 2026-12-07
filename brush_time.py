"""好策阅读时长挂机脚本（写接口）。

默认 dry_run：只打印将要发送的请求，不发。加 --write 才真的上报。

    python brush_time.py --target 3600              # 干跑，看计划
    python brush_time.py --target 3600 --write      # 真刷 1 小时
    Ctrl+C 中断：已上报的部分保留，脚本打印当前累计。

节奏与 auto-haoce 原版一致：每页真 sleep page_delay±jitter 秒，再向
/book/novel/doViewV2 上报该章的累计 dtime（原版 haoce.py:320-365 的等价实现）。
"""
import os
import sys
import json
import time
import random
import hashlib
import argparse
import requests

BASE = "https://appclient.haoce.com"
COOKIE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_uhao.txt")
UA = ("Mozilla/5.0 (Linux; Android 10; XIAOMI Build/QKQ1.190918.001; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/80.0.3987.99 "
      "Mobile Safari/537.36 Html5Plus/1.0 (Immersed/32.0)")
HDR_BASE = {
    "Accept": "application/json",
    "X-Display": "json",
    "Origin": BASE,
    "Referer": f"{BASE}/app/page/readerFull",
    "User-Agent": UA,
    "Content-Type": "application/x-www-form-urlencoded",
    "X-Requested-With": "XMLHttpRequest",
}


def mb(wid):
    return {
        "MB_time": int(time.time()),
        "MB_version": "1.2.8",
        "MB_os[android]": "True",
        "MB_os[version]": "10",
        "MB_os[isBadAndroid]": "False",
        "MB_os[plus]": "True",
        "MB_uuid": "",
        "MB_wid": wid,
        "push_cid": "c449c991aa6ec04b1c639dc6ef6d4db2",
        "push_token": "c449c991aa6ec04b1c639dc6ef6d4db2",
    }


def login_or_reuse(s):
    if os.path.exists(COOKIE_FILE):
        try:
            for c in json.load(open(COOKIE_FILE, encoding="utf-8"))["cookies"]:
                s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
        except Exception:
            pass
    r = s.post(BASE + "/book/me/v2me", data=mb("haoce_main_v2"),
               headers=dict(HDR_BASE, Referer=f"{BASE}/app/page/v2home"), timeout=20)
    if r.json().get("error") == 0:
        return s
    data = {"openid": os.environ.get("HC_OPENID", ""), "psw": os.environ.get("HC_PSW", "")}
    if not all(data.values()):
        sys.exit("cookie 失效且缺 HC_OPENID/HC_PSW，先跑 python web_login.py")
    data.update(mb("haoce_main_v2"))
    r = s.post(BASE + "/index/login/post", data=data,
               headers=dict(HDR_BASE, Origin="https://www.haoce.com"), timeout=20)
    if r.json().get("error") != 0:
        sys.exit(f"重新登录失败: {r.json().get('error_des')!r}")
    json.dump({"saved_at": int(time.time()),
               "cookies": [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
                           for c in s.cookies]},
              open(COOKIE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    print("[login] cookie 已过期，重新登录成功")
    return s


def fetch_book(s, book_id):
    """返回 (novel_id, [章节原始数据], {cp_id: 当前dtime}, 全书dtime, mslad, mslad2)"""
    detail = s.post(BASE + "/app/bookOne/detail/" + str(book_id), data=mb("bookOne"),
                    headers=dict(HDR_BASE, Referer=f"{BASE}/app/page/bookOne"), timeout=20).json()
    novel_id = detail["data"]["book"]["isbn"]["novel_id"]
    lst = s.post(BASE + f"/book/novel/listV2?id={novel_id}&book_id={book_id}", data=mb("bookOne"),
                 headers=HDR_BASE, timeout=20).json()["data"]
    chapters = lst["novel"]["chapter"]
    mslad = lst["mslad"]
    mslad2 = lst["mslad2"]
    gv = s.post(BASE + f"/book/novel/getView/{novel_id}", data=mb("bookOne"),
                headers=HDR_BASE, timeout=20).json()["data"]["vList"]
    dtime_map = {v["cp_id"]: int(v.get("dtime") or 0) for v in gv.values()}
    total = int((gv and sum(dtime_map.values())) or 0)
    return novel_id, chapters, dtime_map, total, mslad, mslad2


def sign_payload(md5A, mslad, mslad2, start_time):
    """复刻阅读器 book/novel/doViewV2 的签名（reader.html 内 vm.doView + vm.ksort）。

    ksort: 键升序拼 k=v&，剔除 chapter/MB_os/MB_time/MB_uuid/MB_version/MB_wid。
    sigin  = md5( timestamp + md5(sigin2) + mslad )
    timestamp2 全程固定为 listV2 的 mslad2；只有 start_time 跟每包响应的 start_time 走。
    """
    keys = [k for k in sorted(md5A.keys())
            if k not in ("chapter", "MB_os", "MB_time", "MB_uuid", "MB_version", "MB_wid")]
    sigin2 = "&".join(f"{k}={md5A[k]}" for k in keys)
    ts = int(time.time())  # HC.timenow() = Date.parse(new Date())/1000
    inner = hashlib.md5(sigin2.encode("utf-8")).hexdigest()
    sigin = hashlib.md5(f"{ts}{inner}{mslad}".encode("utf-8")).hexdigest()
    return {"sigin": sigin, "sigin2": sigin2, "sigin3": f"{ts}{sigin2}{mslad}",
            "timestamp": ts, "timestamp2": mslad2, "start_time": start_time}


def report(s, novel_id, chapter, cp_id, dtime_cum, count, page, page_count,
           book_id, mslad, mslad2, start_time, write, fresh=None):
    """fresh: 无参回调，返回 (mslad, mslad2)。签名被拒时换一个新 nonce 重试一次。"""
    for attempt in (1, 2):
        md5A = {"cp_id": chapter["cp_id"], "site_id": chapter["site_id"],
                "view": chapter["view"], "word": chapter["word"],
                "novel_id": novel_id, "dtime": dtime_cum,
                "page": page, "page_count": page_count}
        data = {"dtime": dtime_cum, "count_v2": count, "page": page,
                "page_count": page_count, "novel_id": novel_id,
                "block_id": 0, "book_id": book_id}
        for k, v in chapter.items():
            data[k] = v
        data.update(sign_payload(md5A, mslad, mslad2, start_time))
        data.update(mb("readerFull"))
        if not write:
            print(f"    [dry] doViewV2 cp={cp_id} dtime={dtime_cum} +{count} page={page}")
            return {"error": 0, "_dry": True}
        r = s.post(BASE + "/book/novel/doViewV2", data=data, headers=HDR_BASE, timeout=25)
        try:
            res = r.json()
        except Exception:
            return {"error": -1, "raw": r.text[:200]}
        msg = (res.get("redirect") or {}).get("msg")
        if not msg or attempt == 2 or fresh is None:
            return res
        mslad, mslad2 = fresh()
        print(f"    ~ cp={cp_id} 被拒({msg})，刷新 nonce 重试", flush=True)
        time.sleep(2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", required=True, help="书号")
    ap.add_argument("--target", type=int, default=3600, help="要新增的秒数")
    ap.add_argument("--page-delay", type=int, default=90)
    ap.add_argument("--jitter", type=int, default=10)
    ap.add_argument("--page-count", type=int, default=20)
    ap.add_argument("--write", action="store_true", help="真的上报；不加只干跑")
    args = ap.parse_args()

    s = requests.Session()
    login_or_reuse(s)
    novel_id, chapters, dtime_map, before, mslad, mslad2 = fetch_book(s, args.book)
    start_time = mslad2  # 前端 vm.start_time = rep.mslad2，随后每包换成响应回值

    def fresh():
        L = s.post(BASE + f"/book/novel/listV2?id={novel_id}&book_id={args.book}",
                   data=mb("bookOne"), headers=HDR_BASE, timeout=20).json()["data"]
        return L["mslad"], L["mslad2"]

    print(f"book {args.book} novel_id {novel_id} 章节 {len(chapters)} 当前累计 {before}s "
          f"({before/3600:.2f}h) mslad={mslad[:8]}… 模式={'WRITE' if args.write else 'DRY-RUN'}")

    order = sorted([c for c in chapters if c["cp_id"] in dtime_map], key=lambda c: dtime_map[c["cp_id"]])
    pages_seen = {c["cp_id"]: 0 for c in chapters}
    gained = 0
    rnd = 0
    fails = 0
    t0 = time.time()
    try:
        while gained < args.target:
            for ch in order:
                if gained >= args.target:
                    break
                cp_id = ch["cp_id"]
                # 阅读器上限：单页停留 >300s 不计，故每包增量必须 <=300
                sleep_s = args.page_delay + random.randint(-args.jitter, args.jitter)
                sleep_s = max(1, min(sleep_s, 300))
                if gained + sleep_s > args.target:
                    sleep_s = args.target - gained
                if args.write:
                    time.sleep(sleep_s)  # 干跑不真等
                new_cum = dtime_map[cp_id] + sleep_s
                page_no = pages_seen[cp_id] % args.page_count
                res = report(s, novel_id, ch, cp_id, new_cum, sleep_s,
                             page_no, args.page_count, args.book,
                             mslad, mslad2, start_time, args.write, fresh)
                err = res.get("error")
                msg = (res.get("redirect") or {}).get("msg")
                if err not in (0, None) or msg:
                    des = msg or res.get("error_des") or res.get("raw") or ""
                    print(f"  !! cp={cp_id} error={err} {str(des)[:120]}", flush=True)
                    if err == 113:
                        print("     限流，退避 20s", flush=True)
                        time.sleep(20)
                    elif "登录" in str(des):
                        sys.exit("登录态失效，停止（跑 python web_login.py 重登）")
                    else:
                        fails += 1
                        if fails >= 3:
                            sys.exit(f"连续/累计 {fails} 包被拒，停止（别硬刷）")
                    continue
                pages_seen[cp_id] += 1
                fails = 0
                if res.get("data", {}).get("start_time"):
                    start_time = res["data"]["start_time"]
                dtime_map[cp_id] = new_cum
                gained += sleep_s
                rnd += 1
                print(f"  [{gained:>5}/{args.target}] cp={cp_id} page={page_no} "
                      f"+{sleep_s}s -> {new_cum}s", flush=True)
    except KeyboardInterrupt:
        print("\n^C 中断，已上报部分保留。")

    if args.write:
        _, _, _, after, _, _ = fetch_book(s, args.book)
        print(f"\n回读：{before}s -> {after}s  实际新增 {after-before}s  计划新增 {gained}s "
              f"用时 {(time.time()-t0)/60:.1f} min  发包 {rnd}")
    else:
        print(f"\n干跑结束：计划发 {rnd} 个 doViewV2，覆盖 {len(set(pages_seen))} 章。"
              f"加 --write 才真上报。")


if __name__ == "__main__":
    main()
