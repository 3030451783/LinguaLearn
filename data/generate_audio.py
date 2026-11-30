# -*- coding: utf-8 -*-
"""用 edge-tts 生成听力材料音频

输出：static/audio/<id>/full.mp3 与 s1.mp3 ... sN.mp3
已存在的文件会跳过，可重复运行。
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import edge_tts

from data.listening_materials import LISTENING_MATERIALS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(ROOT, "static", "audio")


async def synth(text, voice, path, rate="-8%"):
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return False
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(path)
    return True


async def main():
    total_new = 0
    for material in LISTENING_MATERIALS:
        mid = material["id"]
        voice = material["voice"]
        folder = os.path.join(AUDIO_DIR, mid)
        os.makedirs(folder, exist_ok=True)

        # 整篇：句间用换行让语调自然
        full_path = os.path.join(folder, "full.mp3")
        if await synth(" ".join(material["sentences"]), voice, full_path, rate="-10%"):
            total_new += 1
            print(f"  ✔ {mid}/full.mp3")

        for i, sentence in enumerate(material["sentences"], 1):
            p = os.path.join(folder, f"s{i}.mp3")
            if await synth(sentence, voice, p):
                total_new += 1
                print(f"  ✔ {mid}/s{i}.mp3")

    print(f"\n✅ 音频生成完成，新增 {total_new} 个文件")
    print(f"   目录: {AUDIO_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
