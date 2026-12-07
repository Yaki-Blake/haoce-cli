# -*- coding: utf-8 -*-
"""好策朗读音色管理：切换 / 添加。只改 好策 ai_config.json，不动服务、不动U校园。"""
import os, sys, json, shutil, subprocess

CV       = r"F:\devenv\CosyVoice"
CATALOG  = os.path.join(CV, "voice_catalog.json")
HAOCE_CFG = r"E:\好工具\好策刷时长\ai_config.json"
FFBIN    = r"F:\devenv\ffmpeg\ffmpeg-master-latest-win64-gpl\bin"
FFMPEG   = os.path.join(FFBIN, "ffmpeg.exe")

def read_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def write_json(p, o):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2)

def catalog():
    if not os.path.exists(CATALOG):
        return []
    return read_json(CATALOG)

def current():
    try:
        return (read_json(HAOCE_CFG).get("cosyvoice_prompt_wav") or "").strip()
    except Exception:
        return ""

def switch(key):
    cat = catalog()
    if not (1 <= key <= len(cat)):
        print("编号超出范围")
        return
    item = cat[key - 1]
    if not os.path.exists(item["wav"]):
        print("音色文件不存在：" + item["wav"])
        return
    c = read_json(HAOCE_CFG)
    c["cosyvoice_prompt_wav"] = item["wav"]
    c["cosyvoice_prompt_text"] = item.get("text", "")
    write_json(HAOCE_CFG, c)
    print("好策音色已切换为：" + item["name"])
    print("  文件：" + item["wav"])
    print("  下次做题立即生效（好策每次请求自带音色，不用重启服务）")

def add_voice():
    src = input("音频文件路径（可直接把文件拖进来）：").strip().strip('"').strip("'")
    if not os.path.exists(src):
        print("文件不存在：" + src)
        return
    name = input("给这个音色起个名字：").strip()
    if not name:
        print("名字不能空")
        return
    print("正在转写音频生成参考文本（约10秒）...")
    try:
        os.environ["PATH"] = FFBIN + os.pathsep + os.environ.get("PATH", "")
        import whisper
        model = whisper.load_model("base")
        text = (model.transcribe(src, fp16=False).get("text") or "").strip()
    except Exception as e:
        print("自动转写失败：" + repr(e))
        text = ""
    if text:
        print("自动转写：" + text)
    typed = input("直接用这段文本？回车=用自动的，或粘贴你的文本：").strip()
    if typed:
        text = typed
    if not text:
        print("没有参考文本，音色克隆会不准；已取消")
        return
    dst = os.path.join(CV, name + ".wav")
    if os.path.abspath(src) != os.path.abspath(dst):
        r = subprocess.run([FFMPEG, "-y", "-i", src, "-ar", "24000", "-ac", "1",
                            "-c:a", "pcm_s16le", dst],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("转码失败：" + r.stderr[-300:])
            return
    cat = catalog()
    cat.append({"name": name, "wav": dst, "text": text})
    write_json(CATALOG, cat)
    print("已加入音色清单：" + name)
    print("  " + dst)
    print("现在回到菜单选它就能用好策朗读")

def main():
    cat = catalog()
    cur = current()
    print("=" * 50)
    print("  好策朗读音色管理")
    print("  当前音色：" + os.path.basename(cur))
    print("-" * 50)
    for i, item in enumerate(cat, 1):
        mark = "   <== 当前" if item["wav"] == cur else ""
        print("   %d. %s%s" % (i, item["name"], mark))
    print("   a. 添加新音色（从音频文件）")
    print("   q. 取消")
    print("=" * 50)
    k = sys.argv[1].strip() if len(sys.argv) > 1 else input("选一个：").strip()
    if k.lower() == "q":
        print("已取消")
        return
    if k.lower() == "a":
        add_voice()
        return
    if k.isdigit():
        switch(int(k))
    else:
        print("不认识的选择：" + k)

if __name__ == "__main__":
    main()