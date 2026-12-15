#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
屏幕传输 - 接收端

从录屏视频（或导出的图片序列）里解码出原始文件。

依赖: numpy, Pillow，以及系统里的 ffmpeg / ffprobe

用法:
    python recv.py recording.mkv -o data.bin
    python recv.py recording.mkv -o data.bin --crop 2560:1440:0:0
    python recv.py recording.mkv -o data.bin --scale       # 录制分辨率不是 2560x1440 时先缩放
    python recv.py --frames frames/ -o data.bin            # 从 PNG 序列解码

说明:
    录屏必须无损（FFV1 / x264 -qp 0），否则 4x4 色块会被色度抽样糊掉。
    录制区域如果带桌面背景，用 --crop 裁到画面区域，格式 width:height:x:y。
"""

import argparse
import hashlib
import os
import struct
import subprocess
import sys
import zlib

import numpy as np
from PIL import Image

# ---------------------------------------------------------------- 协议常量
# 必须与 send.py 完全一致
W, H = 2560, 1440
CELL = 4
X0, Y0 = 64, 64
COLS, ROWS = 608, 328
DATA_BYTES = ROWS * COLS * 3 // 8
HEADER_BYTES = 32
CHUNK = DATA_BYTES - HEADER_BYTES
MAGIC = b"VSC1"

PALETTE_Y = 16
PALETTE_OFFSET_X = (W - 8 * 32) // 2
CORNERS = ((16, 16), (W - 48, 16), (16, H - 48), (W - 48, H - 48))


def probe_size(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path],
            text=True)
        w, h = out.strip().splitlines()[0].split("x")[:2]
        return int(w), int(h)
    except Exception:
        return None


def iter_video(path, crop=None, scale=False, verbose=False):
    """用 ffmpeg 把视频解成 rgb24 裸帧，逐帧 yield (H, W, 3) 数组。"""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", path]
    vf = []
    if crop:
        vf.append(f"crop={crop}")
    if scale:
        vf.append(f"scale={W}:{H}:flags=neighbor")
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE,
        stderr=None if verbose else subprocess.DEVNULL)
    n = W * H * 3
    try:
        while True:
            raw = proc.stdout.read(n)
            if len(raw) < n:
                break
            yield np.frombuffer(raw, np.uint8).reshape(H, W, 3)
    finally:
        if proc.poll() is None:
            proc.terminate()      # 提前收够了就别等 ffmpeg 解码完
        try:
            proc.stdout.close()
        except Exception:
            pass
        proc.wait()


def iter_images(path):
    names = sorted(f for f in os.listdir(path)
                   if f.lower().endswith((".png", ".bmp", ".tif", ".tiff")))
    for name in names:
        arr = np.asarray(Image.open(os.path.join(path, name)).convert("RGB"))
        if arr.shape[:2] != (H, W):
            print(f"跳过 {name}: 尺寸 {arr.shape[1]}x{arr.shape[0]} 不是 {W}x{H}")
            continue
        yield arr


def is_data_frame(frame):
    """4 个角标必须都是黑的，否则这一帧不是数据画面。"""
    for x, y in CORNERS:
        if frame[y + 4:y + 28, x + 4:x + 28].max() > 90:
            return False
    return True


def thresholds(frame):
    """从调色板条现算每个通道的判决阈值，抵消录制带来的色偏。"""
    vals = []
    for i in range(8):
        x = PALETTE_OFFSET_X + i * 32 + 8
        block = frame[PALETTE_Y + 8:PALETTE_Y + 24, x:x + 16]
        vals.append(block.reshape(-1, 3).mean(axis=0, dtype=np.float32))
    vals = np.array(vals)
    return (vals.min(axis=0) + vals.max(axis=0)) / 2.0


def decode(frame, thr):
    """一帧 → (session, idx, total, file_size, payload)；解不出来返回 None。

    每个 4x4 单元只取中间 2x2 像素求和判别，避开单元边界的模糊过渡带。
    """
    grid = frame[Y0:Y0 + ROWS * CELL, X0:X0 + COLS * CELL].reshape(ROWS, CELL, COLS, CELL, 3)
    sums = grid[:, 1:3, :, 1:3, :].sum(axis=(1, 3), dtype=np.uint16)
    bits = (sums > np.rint(thr * 4).astype(np.uint16)).astype(np.uint8)
    blob = np.packbits(bits.reshape(-1)).tobytes()

    magic, sid, idx, total, file_size, plen, crc = struct.unpack(
        ">4sIIIQII", blob[:HEADER_BYTES])
    if magic != MAGIC or plen > CHUNK or total == 0 or idx >= total:
        return None
    payload = blob[HEADER_BYTES:HEADER_BYTES + plen]
    if zlib.crc32(payload) != crc:
        return None
    return sid, idx, total, file_size, payload


def main():
    ap = argparse.ArgumentParser(description="屏幕传输接收端")
    ap.add_argument("video", nargs="?", help="录屏文件")
    ap.add_argument("--frames", help="改为读取 PNG 序列目录")
    ap.add_argument("-o", "--output", default="received.bin", help="输出文件")
    ap.add_argument("--crop", help="先裁切，格式 宽:高:x:y")
    ap.add_argument("--scale", action="store_true", help="先缩放成 2560x1440")
    ap.add_argument("--partial", action="store_true", help="缺帧也照样写出（补零）")
    ap.add_argument("-v", "--verbose", action="store_true", help="显示 ffmpeg 的报错输出")
    args = ap.parse_args()

    if args.frames:
        source = iter_images(args.frames)
    elif args.video:
        if args.video.lower().endswith((".png", ".bmp", ".tif", ".tiff")):
            source = iter_images(os.path.dirname(args.video) or ".")
        else:
            size = probe_size(args.video)
            if size and size != (W, H) and not args.scale and not args.crop:
                print(f"警告: 视频分辨率是 {size[0]}x{size[1]}，不是 {W}x{H}")
                print("      请加 --crop 宽:高:x:y 裁到画面区域，或加 --scale 强制缩放")
            source = iter_video(args.video, args.crop, args.scale, args.verbose)
    else:
        sys.exit("需要提供录屏文件，或用 --frames 指定图片目录")

    buf = None
    have = None
    session = None
    total = 0
    file_size = 0
    stat = {"scan": 0, "valid": 0, "dup": 0, "bad": 0}

    for frame in source:
        stat["scan"] += 1
        if not is_data_frame(frame):
            continue
        result = decode(frame, thresholds(frame))
        if result is None:
            stat["bad"] += 1
            continue

        sid, idx, tot, fsize, payload = result
        stat["valid"] += 1

        if buf is None:
            session, total, file_size = sid, tot, fsize
            buf = bytearray(file_size)
            have = bytearray(tot)
            print(f"会话 {sid:08x}  共 {total} 帧  文件 {file_size} 字节 "
                  f"({file_size / 1048576:.2f} MB)")
        if sid != session:
            continue
        if have[idx]:
            stat["dup"] += 1
            continue

        buf[idx * CHUNK:idx * CHUNK + len(payload)] = payload
        have[idx] = 1
        got = sum(have)
        if got % 50 == 0 or got == total:
            print(f"  进度 {got}/{total}  ({got * 100 // total}%)", flush=True)
        if got == total:
            break

    if buf is None:
        sys.exit("一帧都没解出来：确认录制是无损的，且分辨率/裁切参数正确")

    missing = [i for i, v in enumerate(have) if not v]
    print(f"扫描 {stat['scan']} 帧，命中 {stat['valid']}，重复 {stat['dup']}，坏帧 {stat['bad']}")
    if missing:
        print(f"缺 {len(missing)} 帧: {missing[:20]}{' ...' if len(missing) > 20 else ''}")
        if not args.partial:
            sys.exit("缺帧未写出。请重播一轮再录，或加 --partial 强制写出（缺失部分为 0）")

    out = bytes(buf[:file_size])
    with open(args.output, "wb") as f:
        f.write(out)
    print(f"已写出 {args.output}")
    print(f"SHA-256 {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
