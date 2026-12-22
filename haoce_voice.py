# -*- coding: utf-8 -*-
"""好策朗读音色管理：切换 / 添加。只改 好策 ai_config.json，不动服务、不动U校园。

切换音色强制两步：先选参考音频 .wav，再选这段音频对应的逐字文本 .txt。
音频和文本严格配对后才写入配置，避免本地 Qwen3-TTS 因文本与音频不匹配而乱生成。
"""
import os, sys, json, shutil, subprocess

CV        = r"E:\音频参考"  # 音色库沿用已整理好的参考音频目录
HERE      = r"E:\好工具\好策刷时长"
VOICES    = os.path.join(HERE, "voices")
CATALOG   = os.path.join(CV, "voice_catalog.json")
HAOCE_CFG = os.path.join(HERE, "ai_config.json")
FFBIN     = r"F:\devenv\ffmpeg\ffmpeg-master-latest-win64-gpl\bin"
FFMPEG    = os.path.join(FFBIN, "ffmpeg.exe")
def read_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _default_ref():
    """默认参考音频/文本名：优先读本地 ai_config.json（gitignored，不进仓库），
    取不到就用中性占位名。避免把用户真实姓名写进公开仓库。"""
    try:
        cfg = read_json(HAOCE_CFG)
        wav = (cfg.get("cosyvoice_prompt_wav") or "").strip()
        if wav:
            stem = os.path.splitext(os.path.basename(wav))[0]
            return os.path.basename(wav), stem + ".txt"
    except Exception:
        pass
    return "voice_ref.wav", "voice_ref.txt"


DEFAULT_WAV, DEFAULT_TXT = _default_ref()


def write_json(p, o):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2)


def _put_first(files, name):
    """把指定文件挪到列表第一，回车就默认选它。"""
    return [p for p in files if os.path.basename(p) == name] + \
           [p for p in files if os.path.basename(p) != name]


def catalog():
    if not os.path.exists(CATALOG):
        return []
    return read_json(CATALOG)


def current():
    try:
        return (read_json(HAOCE_CFG).get("cosyvoice_prompt_wav") or "").strip()
    except Exception:
        return ""


def _scan(ext):
    """在参考音色库根目录 + 好策 voices 目录里找指定后缀的文件。"""
    found = []
    for d in (CV, VOICES):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith(ext):
                    p = os.path.join(d, f)
                    if p not in found:
                        found.append(p)
    return found


def pick_file(title, files, allow_paste=True):
    """编号选择或直接拖入路径；返回绝对路径，取消返回 None。"""
    print("  " + title)
    if files:
        for i, p in enumerate(files, 1):
            print("     %d. %s" % (i, os.path.basename(p)))
    else:
        print("     （列表为空，可直接拖入文件路径）")
    tip = "输入编号"
    if allow_paste:
        tip += " / 拖入文件路径（回车=默认项）"
    raw = input("     " + tip + "，q 取消：").strip().strip('"').strip("'")
    if not raw and files:
        print("     （回车=默认：" + os.path.basename(files[0]) + "）")
        return os.path.abspath(files[0])
    if raw.lower() == "q":
        return None
    if raw.isdigit() and files and 1 <= int(raw) <= len(files):
        return os.path.abspath(files[int(raw) - 1])
    if allow_paste and raw and os.path.exists(raw):
        return os.path.abspath(raw)
    print("  无效选择：" + raw)
    return None


def switch_interactive():
    """两次独立选择：先音频，再这段音频对应的逐字文本。"""
    print("-" * 50)
    print("  第 1 步 / 共 2 步：选参考音频（.wav）")
    wavs = _put_first(_scan(".wav"), DEFAULT_WAV)
    wav = pick_file("可选参考音频：", wavs)
    if not wav:
        print("已取消")
        return

    print("-" * 50)
    print("  第 2 步 / 共 2 步：选这段音频对应的逐字文本（.txt）")
    stem = os.path.splitext(os.path.basename(wav))[0]
    same = os.path.join(os.path.dirname(wav), stem + ".txt")
    txts = _put_first(_scan(".txt"), DEFAULT_TXT)
    if same in txts:
        txts = [same] + [t for t in txts if t != same]
    if os.path.exists(same):
        print("  找到同名文本：" + os.path.basename(same) + "（选第 1 项即可）")
    else:
        print("  未找到同名 .txt，请仔细选对应文本或拖入")
    txt = pick_file("可选逐字文本：", txts)
    if not txt:
        print("已取消")
        return

    with open(txt, encoding="utf-8") as f:
        text = f.read().strip()
    if not text:
        print("文本文件是空的：" + txt)
        return
    print("  这段文本开头：" + text[:80])

    c = read_json(HAOCE_CFG)
    c["cosyvoice_prompt_wav"] = wav
    c["cosyvoice_prompt_text"] = text
    write_json(HAOCE_CFG, c)
    print("=" * 50)
    print("  配好了：音频 + 逐字文本（严格对应）")
    print("    音频：" + wav)
    print("    文本：" + os.path.basename(txt))
    print("    下次做题立即生效，不用重启 Qwen3-TTS 服务")


def add_voice():
    """两步：先拖入参考音频 .wav，再拖入这段音频对应的逐字文本 .txt；不做 AI 转写。"""
    print("-" * 50)
    print("  第 1 步 / 共 2 步：拖入参考音频（.wav）")
    src = input("  音频文件路径（可直接把文件拖进来）：").strip().strip('"').strip("'")
    if not src:
        print("已取消")
        return
    if not os.path.exists(src):
        print("文件不存在：" + src)
        return
    if not src.lower().endswith(".wav"):
        print("参考音频必须是 .wav：" + src)
        return

    print("-" * 50)
    print("  第 2 步 / 共 2 步：拖入这段音频对应的逐字文本（.txt）")
    txt_src = input("  文本文件路径（可直接把文件拖进来）：").strip().strip('"').strip("'")
    if not txt_src:
        print("已取消")
        return
    if not os.path.exists(txt_src):
        print("文件不存在：" + txt_src)
        return
    if not txt_src.lower().endswith(".txt"):
        print("逐字文本必须是 .txt：" + txt_src)
        return
    with open(txt_src, encoding="utf-8") as f:
        text = f.read().strip()
    if not text:
        print("文本文件是空的：" + txt_src)
        return
    print("  这段文本开头：" + text[:80])

    name = input("给这个音色起个名字：").strip()
    if not name:
        print("名字不能空")
        return
    os.environ["PATH"] = FFBIN + os.pathsep + os.environ.get("PATH", "")
    dst = os.path.join(CV, name + ".wav")
    if os.path.abspath(src) != os.path.abspath(dst):
        r = subprocess.run([FFMPEG, "-y", "-i", src, "-ar", "24000", "-ac", "1",
                            "-c:a", "pcm_s16le", dst],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("转码失败：" + r.stderr[-300:])
            return
    # 同步把逐字文本写成同名 .txt，方便切换时第 2 步直接选它
    txt_dst = os.path.join(CV, name + ".txt")
    with open(txt_dst, "w", encoding="utf-8") as f:
        f.write(text)
    cat = catalog()
    cat.append({"name": name, "wav": dst, "text": text})
    write_json(CATALOG, cat)
    print("已加入音色清单：" + name)
    print("  " + dst)
    print("  " + txt_dst + "（逐字文本，切换时选它）")

def main():
    cur = current()
    print("=" * 50)
    print("  好策朗读音色管理")
    print("  当前音色：" + os.path.basename(cur))
    print("-" * 50)
    print("  1. 切换音色（第1步选音频 .wav → 第2步选对应文本 .txt）")
    print("  2. 查看当前音频 + 文本")
    print("   a. 添加新音色（拖入 wav + 对应 txt）")
    print("   q. 取消")
    print("=" * 50)
    k = sys.argv[1].strip() if len(sys.argv) > 1 else input("选一个：").strip()
    if k.lower() == "q":
        print("已取消")
        return
    if k.lower() == "a":
        add_voice()
        return
    if k == "1":
        switch_interactive()
        return
    if k == "2":
        try:
            cfg = read_json(HAOCE_CFG)
            print("  音频：" + (cfg.get("cosyvoice_prompt_wav") or ""))
            print("  文本：" + (cfg.get("cosyvoice_prompt_text") or ""))
        except Exception as e:
            print("读配置失败：" + repr(e))
        return
    print("不认识的选择：" + k)


if __name__ == "__main__":
    main()
