#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
屏幕传输 - 发送端

把文件切片后渲染成「全屏 8 色网格」，以固定帧率循环播放。接收端从录屏文件里还原。

依赖: numpy, Pillow  (tkinter 为 Python 标准库)

用法:
    python send.py data.bin                        # 全屏播放
    python send.py data.bin --fps 30 --loops 3     # 指定帧率与重播轮数
    python send.py data.bin --headless 20 --out frames/    # 不显示，只导出 PNG（自测用）

参数说明:
    --fps     每次画面切换的频率，30 即 30 帧/秒（显示器 60Hz 时最稳）
    --loops   整个文件循环播放多少轮，丢帧靠多轮补齐
    --delay   倒数秒数，给自己留出点开始录屏的时间
"""

import argparse
import hashlib
import math
import os
import struct
import sys
import time
import zlib

import numpy as np
from PIL import Image

# ---------------------------------------------------------------- 协议常量
# 这些常量必须与 recv.py 完全一致，改动任何一项两端都要同步
W, H = 2560, 1440          # 画面尺寸
CELL = 4                   # 每个数据单元的像素边长
X0, Y0 = 64, 64            # 数据区左上角
COLS, ROWS = 608, 328      # 数据区单元矩阵
DATA_BYTES = ROWS * COLS * 3 // 8      # 每帧可承载的字节数 74784
HEADER_BYTES = 32                      # 帧头长度
CHUNK = DATA_BYTES - HEADER_BYTES      # 每帧有效载荷 74752
MAGIC = b"VSC1"

PALETTE_Y = 16
PALETTE_OFFSET_X = (W - 8 * 32) // 2   # 调色板 8 个色块水平居中
CORNERS = ((16, 16), (W - 48, 16), (16, H - 48), (W - 48, H - 48))

# 8 色 = R/G/B 三个通道各自开或关，顺序即 (r, g, b) 的二进制
PALETTE = [
    (0, 0, 0), (0, 0, 255), (0, 255, 0), (0, 255, 255),
    (255, 0, 0), (255, 0, 255), (255, 255, 0), (255, 255, 255),
]


def build_base():
    """白底 + 4 个角标 + 调色板条，这部分每帧都一样，只算一次。"""
    img = np.full((H, W, 3), 255, dtype=np.uint8)
    for x, y in CORNERS:
        img[y:y + 32, x:x + 32] = 0
    for i, color in enumerate(PALETTE):
        x = PALETTE_OFFSET_X + i * 32
        img[PALETTE_Y:PALETTE_Y + 32, x:x + 32] = color
    return img


def pack_frame(chunk, sid, idx, total, file_size):
    """把一段载荷打包成完整的一帧字节流（帧头 + 补齐后的载荷）。"""
    payload = chunk.ljust(CHUNK, b"\x00")
    header = struct.pack(
        ">4sIIIQII",
        MAGIC, sid, idx, total, file_size, len(chunk), zlib.crc32(chunk),
    )
    return header + payload


def render(canvas, blob):
    """字节流 → 全屏 RGB 图像（直接写进 canvas 的数据区，避免每帧复制整屏）。"""
    bits = np.unpackbits(np.frombuffer(blob, dtype=np.uint8)).reshape(ROWS, COLS, 3)
    grid = (bits * 255).repeat(CELL, axis=0).repeat(CELL, axis=1)
    canvas[Y0:Y0 + ROWS * CELL, X0:X0 + COLS * CELL] = grid
    return canvas


def main():
    ap = argparse.ArgumentParser(description="屏幕传输发送端")
    ap.add_argument("file", help="要发送的文件")
    ap.add_argument("--fps", type=float, default=30.0, help="画面帧率，默认 30")
    ap.add_argument("--loops", type=int, default=3, help="循环播放轮数，默认 3")
    ap.add_argument("--delay", type=float, default=3.0, help="开始前倒数秒数")
    ap.add_argument("--headless", type=int, default=0, help="只导出前 N 帧为 PNG，不开窗口")
    ap.add_argument("--out", default="frames", help="--headless 时的输出目录")
    args = ap.parse_args()

    with open(args.file, "rb") as f:
        data = f.read()
    size = len(data)
    if size == 0:
        sys.exit("文件是空的")

    total = max(1, math.ceil(size / CHUNK))
    chunks = [data[i * CHUNK:(i + 1) * CHUNK] for i in range(total)]
    sid = zlib.crc32(data) & 0xFFFFFFFF

    print(f"文件      : {args.file}")
    print(f"大小      : {size} 字节 ({size / 1048576:.2f} MB)")
    print(f"分片      : {total} 帧，每帧 {CHUNK} 字节")
    print(f"单轮耗时  : {total / args.fps:.1f} s，共 {args.loops} 轮")
    print(f"SHA-256   : {hashlib.sha256(data).hexdigest()}")
    print(f"会话号    : {sid:08x}")
    sys.stdout.flush()

    if args.headless:
        os.makedirs(args.out, exist_ok=True)
        buf = build_base()
        n = min(args.headless, total)
        for idx in range(n):
            blob = pack_frame(chunks[idx], sid, idx, total, size)
            Image.fromarray(render(buf, blob)).save(
                os.path.join(args.out, f"{idx:06d}.png"))
        print(f"已导出 {n} 帧到 {args.out}/")
        return

    import tkinter as tk
    from PIL import ImageTk

    buf = build_base()
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{W}x{H}+0+0")
    root.configure(bg="white", cursor="none")
    root.attributes("-topmost", True)

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    if (sw, sh) != (W, H):
        print(f"警告: 屏幕是 {sw}x{sh}，不是 {W}x{H}，画面可能被裁切或缩放")

    canvas = tk.Canvas(root, width=W, height=H, highlightthickness=0, bd=0, bg="white")
    canvas.pack(fill="both", expand=True)
    item = canvas.create_image(0, 0, anchor="nw")

    state = {"run": True, "photo": None}
    root.bind("<Escape>", lambda e: state.__setitem__("run", False))
    root.focus_force()

    def show(frame):
        state["photo"] = ImageTk.PhotoImage(Image.fromarray(frame))
        canvas.itemconfigure(item, image=state["photo"])

    # 倒数，方便你切到录屏软件
    for k in range(int(args.delay), 0, -1):
        canvas.delete("count")
        canvas.create_text(W // 2, H // 2, text=str(k), fill="black",
                           font=("Helvetica", 240), tags="count")
        root.update()
        time.sleep(1.0)
    canvas.delete("count")
    canvas.configure(bg="black")
    root.update()

    period = 1.0 / args.fps
    t_next = time.perf_counter()
    done = 0
    slow = 0
    unit = max(1, int(args.fps))

    try:
        for loop in range(args.loops):
            if not state["run"]:
                break
            # 每轮错开起点，避免丢帧位置和播放周期对齐
            start = (loop * (total // 3)) % total if total > 3 else 0
            t0 = time.perf_counter()
            for i in range(total):
                if not state["run"]:
                    break
                idx = (start + i) % total
                blob = pack_frame(chunks[idx], sid, idx, total, size)
                show(render(buf, blob))
                root.update()
                done += 1
                if done % unit == 0:
                    print(f"第 {loop + 1} 轮  {i + 1}/{total} 帧", flush=True)
                t_next += period
                delay = t_next - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                else:
                    t_next = time.perf_counter()
                    slow += 1
                    if slow == unit:
                        print("提示: 实际帧率低于设定值，改用 --fps 20 可让画面更稳", flush=True)
            print(f"第 {loop + 1} 轮播放完毕，实际 {total / (time.perf_counter() - t0):.1f} fps",
                  flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        canvas.configure(bg="white")
        canvas.delete(item)
        root.update()
        time.sleep(0.3)
        root.destroy()


if __name__ == "__main__":
    main()
