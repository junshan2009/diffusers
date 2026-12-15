#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线虚拟机环境诊断，供后续调整 send.py / recv.py 使用。

只使用 Python 标准库即可完成基础检查；检测到 numpy / Pillow 时会增加测试。
不联网、不安装软件、不修改系统设置，也不保存桌面截图。

用法：
    python test.py
    python test.py --gui-test
    python test.py --gui-test --fps 30 --seconds 3
    python test.py --record-test
    python test.py -o vm_test_report.json

--gui-test 会短暂全屏显示颜色和数据网格，按 Esc 可提前结束。
--record-test 会用 ffmpeg 试录 2 秒屏幕，临时视频在测试后自动删除。
"""

import argparse
import datetime
import importlib
import importlib.util
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = 2
HERE = Path(__file__).resolve().parent


def read_text(path, limit=4000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit).strip()
    except (OSError, IOError):
        return None


def run_command(cmd, timeout=10):
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            errors="replace",
            timeout=timeout,
        )
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout[-16000:],
            "stderr": proc.stderr[-8000:],
            "elapsed_seconds": round(time.perf_counter() - start, 4),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": None,
            "stdout": (exc.stdout or "")[-16000:] if isinstance(exc.stdout, str) else "",
            "stderr": "命令超时",
            "elapsed_seconds": round(time.perf_counter() - start, 4),
            "timeout": True,
        }
    except Exception as exc:
        return {
            "returncode": None,
            "stdout": "",
            "stderr": "%s: %s" % (type(exc).__name__, exc),
            "elapsed_seconds": round(time.perf_counter() - start, 4),
        }


def system_info():
    info = {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "byteorder": sys.byteorder,
    }
    os_release = read_text("/etc/os-release")
    if os_release:
        info["os_release"] = os_release
    cpuinfo = read_text("/proc/cpuinfo", 200000)
    if cpuinfo:
        match = re.search(r"(?m)^model name\s*:\s*(.+)$", cpuinfo)
        if match:
            info["cpu_model"] = match.group(1).strip()
        info["hypervisor_cpu_flag"] = bool(
            re.search(r"(?m)^flags\s*:.*\bhypervisor\b", cpuinfo)
        )
    meminfo = read_text("/proc/meminfo")
    if meminfo:
        match = re.search(r"(?m)^MemTotal:\s+(\d+)\s+kB", meminfo)
        if match:
            info["memory_total_mib"] = round(int(match.group(1)) / 1024, 1)
    for key, path in (
        ("dmi_sys_vendor", "/sys/class/dmi/id/sys_vendor"),
        ("dmi_product_name", "/sys/class/dmi/id/product_name"),
        ("dmi_product_version", "/sys/class/dmi/id/product_version"),
    ):
        value = read_text(path, 300)
        if value:
            info[key] = value
    detect_virt = shutil.which("systemd-detect-virt")
    if detect_virt:
        result = run_command([detect_virt], timeout=5)
        info["virtualization"] = {
            "returncode": result["returncode"],
            "name": result["stdout"].strip() or "none",
            "stderr": result["stderr"].strip(),
        }
    try:
        usage = shutil.disk_usage(str(Path.cwd()))
        info["working_disk_free_gib"] = round(usage.free / (1024 ** 3), 2)
    except OSError:
        pass
    return "info", info, "%s；%s 核 CPU" % (info["platform"], info["cpu_count"])


def python_info():
    import locale

    return "info", {
        "version": sys.version,
        "version_info": list(sys.version_info[:5]),
        "implementation": platform.python_implementation(),
        "executable": sys.executable,
        "is_64bit": sys.maxsize > 2 ** 32,
        "filesystem_encoding": sys.getfilesystemencoding(),
        "preferred_encoding": locale.getpreferredencoding(False),
        "default_recursion_limit": sys.getrecursionlimit(),
    }, "Python %s (%s)" % (platform.python_version(), platform.python_implementation())


def dependency_info():
    result = {}
    missing = []
    for module_name, report_name in (("numpy", "numpy"), ("PIL", "Pillow"), ("tkinter", "tkinter")):
        try:
            module = importlib.import_module(module_name)
            item = {"import_ok": True, "version": getattr(module, "__version__", None)}
            if module_name == "tkinter":
                item["tk_version"] = str(module.TkVersion)
                item["tcl_version"] = str(module.TclVersion)
            elif module_name == "PIL":
                try:
                    grab = importlib.import_module("PIL.ImageGrab")
                    item["image_grab_import_ok"] = True
                    item["image_grab_features"] = [
                        name for name in ("grab", "grabclipboard") if hasattr(grab, name)
                    ]
                except Exception as exc:
                    item["image_grab_import_ok"] = False
                    item["image_grab_error"] = "%s: %s" % (type(exc).__name__, exc)
            result[report_name] = item
        except Exception as exc:
            missing.append(report_name)
            result[report_name] = {
                "import_ok": False,
                "error": "%s: %s" % (type(exc).__name__, exc),
            }
    status = "ok" if not missing else "fail"
    summary = "依赖均可导入" if not missing else "缺少/无法导入: " + ", ".join(missing)
    return status, result, summary


def windows_display_info():
    """读取 Windows 原生分辨率、DPI、虚拟桌面和刷新率。"""
    if platform.system() != "Windows":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        user32.GetDC.argtypes = [wintypes.HWND]
        user32.GetDC.restype = wintypes.HDC
        user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        user32.ReleaseDC.restype = ctypes.c_int
        gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
        gdi32.GetDeviceCaps.restype = ctypes.c_int

        metrics = lambda index: user32.GetSystemMetrics(index)
        info = {
            "primary_size": [metrics(0), metrics(1)],
            "virtual_screen_origin": [metrics(76), metrics(77)],
            "virtual_screen_size": [metrics(78), metrics(79)],
            "monitor_count": metrics(80),
        }
        hdc = user32.GetDC(None)
        if not hdc:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            caps = {
                "dpi_x": 88,
                "dpi_y": 89,
                "desktop_width": 118,
                "desktop_height": 117,
                "refresh_hz": 116,
                "bits_per_pixel": 12,
            }
            for name, index in caps.items():
                info[name] = gdi32.GetDeviceCaps(hdc, index)
        finally:
            user32.ReleaseDC(None, hdc)
        return info
    except Exception as exc:
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def display_environment():
    names = (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_SESSION_TYPE",
        "XDG_CURRENT_DESKTOP",
        "DESKTOP_SESSION",
        "GDK_BACKEND",
        "QT_QPA_PLATFORM",
    )
    env = {name: os.environ[name] for name in names if os.environ.get(name)}
    result = {"environment": env, "tools": {}}
    xrandr = shutil.which("xrandr")
    result["tools"]["xrandr"] = xrandr
    if xrandr:
        command = run_command([xrandr, "--current"], timeout=8)
        result["xrandr"] = command
        modes = []
        for line in command["stdout"].splitlines():
            match = re.match(r"\s*(\d+x\d+)\s+(.*)$", line)
            if match and "*" in match.group(2):
                current = re.search(r"(\d+(?:\.\d+)?)\*", match.group(2))
                modes.append({
                    "mode": match.group(1),
                    "refresh_hz": float(current.group(1)) if current else None,
                })
        result["current_modes"] = modes

    if platform.system() == "Windows":
        result["windows"] = windows_display_info()
        status = "info"
        if result["windows"] and "error" not in result["windows"]:
            summary = "Windows 桌面 %dx%d，刷新率 %s Hz，DPI %s" % (
                result["windows"]["primary_size"][0],
                result["windows"]["primary_size"][1],
                result["windows"].get("refresh_hz"),
                result["windows"].get("dpi_x"),
            )
        else:
            summary = "Windows 桌面；原生显示信息读取失败，详见本项 data"
    else:
        has_display = bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))
        status = "info" if has_display else "warn"
        summary = "显示环境: " + (
            ", ".join("%s=%s" % item for item in env.items())
            if env else "未检测到 DISPLAY/WAYLAND_DISPLAY"
        )
    return status, result, summary


def tk_screen_info():
    try:
        import tkinter as tk
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "tkinter 不可用"

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        width = root.winfo_screenwidth()
        height = root.winfo_screenheight()
        info = {
            "screen_width": width,
            "screen_height": height,
            "screen_mm_width": root.winfo_screenmmwidth(),
            "screen_mm_height": root.winfo_screenmmheight(),
            "screen_depth": root.winfo_screendepth(),
            "screen_visual": root.winfo_screenvisual(),
            "max_size": list(root.maxsize()),
            "pixels_per_inch": round(float(root.winfo_fpixels("1i")), 3),
            "tk_scaling": float(root.tk.call("tk", "scaling")),
            "expected_by_sender": [2560, 1440],
            "matches_sender_resolution": [width, height] == [2560, 1440],
        }
        status = "ok" if info["matches_sender_resolution"] else "warn"
        summary = "Tk 屏幕 %dx%d；发送端当前按 2560x1440 设计" % (width, height)
        return status, info, summary
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "无法连接图形显示（无界面虚拟机中属预期）"
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def tool_info():
    result = {}
    missing = []
    for name in ("ffmpeg", "ffprobe"):
        path = shutil.which(name)
        item = {"path": path}
        if path:
            command = run_command([path, "-version"], timeout=8)
            item["returncode"] = command["returncode"]
            item["version"] = command["stdout"].splitlines()[0] if command["stdout"] else ""
            item["stderr"] = command["stderr"].strip()
            if command["returncode"] != 0:
                missing.append(name)
        else:
            missing.append(name)
        result[name] = item

    ffmpeg_path = result["ffmpeg"]["path"]
    if ffmpeg_path:
        encoders = run_command([ffmpeg_path, "-hide_banner", "-encoders"], timeout=12)
        devices = run_command([ffmpeg_path, "-hide_banner", "-devices"], timeout=12)
        wanted_encoders = {}
        for name in ("ffv1", "libx264", "rawvideo", "png"):
            wanted_encoders[name] = bool(re.search(
                r"(?m)^\s*[A-Z.]+\s+" + re.escape(name) + r"\s", encoders["stdout"]
            ))
        result["encoders"] = wanted_encoders
        result["input_devices"] = {
            name: bool(re.search(r"(?m)^\s*[D ][E ]\s+" + re.escape(name) + r"\s", devices["stdout"]))
            for name in ("x11grab", "kmsgrab", "gdigrab", "avfoundation")
        }
        result["command_errors"] = {
            "encoders": encoders["stderr"].strip(),
            "devices": devices["stderr"].strip(),
        }
    status = "ok" if not missing else "warn"
    summary = "ffmpeg/ffprobe 可用" if not missing else "未找到或无法运行: " + ", ".join(missing)
    return status, result, summary


def ffmpeg_codec_test():
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return "skip", {"reason": "ffmpeg 不在 PATH 中"}, "跳过 FFV1 编解码测试"
    with tempfile.TemporaryDirectory(prefix="vm_screen_test_") as tmp:
        video = os.path.join(tmp, "codec_test.mkv")
        encode_cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30",
            "-frames:v", "10", "-c:v", "ffv1", "-level", "3",
            "-pix_fmt", "bgr0", video,
        ]
        encode = run_command(encode_cmd, timeout=30)
        result = {"encode": encode}
        if encode["returncode"] != 0 or not os.path.exists(video):
            return "fail", result, "FFV1 编码失败"
        result["encoded_bytes"] = os.path.getsize(video)
        decode = run_command([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-i", video, "-f", "null", "-"
        ], timeout=30)
        result["decode"] = decode
        if decode["returncode"] != 0:
            return "fail", result, "FFV1 解码失败"
        return "ok", result, "FFV1 编解码通过（320x180，10 帧）"


def load_local_module(name):
    path = HERE / (name + ".py")
    if not path.is_file():
        return None, "同目录没有 %s.py" % name
    try:
        spec = importlib.util.spec_from_file_location("vm_diagnostic_" + name, str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, None
    except Exception as exc:
        return None, "%s.py 导入失败: %s: %s" % (name, type(exc).__name__, exc)


def benchmark(func, repeat, warmup=2):
    for _ in range(warmup):
        func()
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        value = func()
        samples.append((time.perf_counter() - start) * 1000.0)
    ordered = sorted(samples)
    return value, {
        "repeat": repeat,
        "mean_ms": round(statistics.mean(samples), 4),
        "median_ms": round(statistics.median(samples), 4),
        "min_ms": round(min(samples), 4),
        "p95_ms": round(ordered[min(len(ordered) - 1, int(math.ceil(len(ordered) * 0.95)) - 1)], 4),
        "max_ms": round(max(samples), 4),
    }


def protocol_test():
    send, send_error = load_local_module("send")
    recv, recv_error = load_local_module("recv")
    if send is None or recv is None:
        return "skip", {"send": send_error, "recv": recv_error}, "跳过协议测试：请将 test.py 与 send.py、recv.py 放在同一目录"

    try:
        import numpy as np
        payload = os.urandom(send.CHUNK)
        sid = 0x12345678
        blob = send.pack_frame(payload, sid, 0, 1, len(payload))
        canvas = send.build_base()
        _, render_stats = benchmark(lambda: send.render(canvas, blob), 30)
        frame = send.render(canvas, blob).copy()

        def decode_once():
            return recv.decode(frame, recv.thresholds(frame))

        decoded, decode_stats = benchmark(decode_once, 20)
        valid = (
            decoded is not None
            and decoded[0] == sid
            and decoded[1] == 0
            and decoded[2] == 1
            and decoded[3] == len(payload)
            and decoded[4] == payload
        )
        info = {
            "roundtrip_ok": valid,
            "resolution": [send.W, send.H],
            "cell_pixels": send.CELL,
            "grid_columns": send.COLS,
            "grid_rows": send.ROWS,
            "chunk_bytes": send.CHUNK,
            "constants_match": all(
                getattr(send, name) == getattr(recv, name)
                for name in ("W", "H", "CELL", "X0", "Y0", "COLS", "ROWS", "CHUNK", "MAGIC")
            ),
            "numpy_version": np.__version__,
            "render_benchmark": render_stats,
            "decode_benchmark": decode_stats,
        }
        if not valid or not info["constants_match"]:
            return "fail", info, "send/recv 协议闭环或常量一致性检查失败"
        info["estimated_render_fps_cpu_only"] = round(1000.0 / render_stats["mean_ms"], 1)
        info["estimated_decode_fps_cpu_only"] = round(1000.0 / decode_stats["mean_ms"], 1)
        summary = "协议闭环通过；渲染 %.2f ms/帧，解码 %.2f ms/帧" % (
            render_stats["mean_ms"], decode_stats["mean_ms"]
        )
        return "ok", info, summary
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "协议测试异常"


def capture_pixel(root):
    from PIL import ImageGrab

    x = root.winfo_rootx() + root.winfo_width() // 2
    y = root.winfo_rooty() + root.winfo_height() // 2
    kwargs = {"bbox": (x, y, x + 1, y + 1)}
    display = os.environ.get("DISPLAY")
    if display and platform.system() == "Linux":
        kwargs["xdisplay"] = display
    try:
        image = ImageGrab.grab(**kwargs)
    except TypeError:
        kwargs.pop("xdisplay", None)
        image = ImageGrab.grab(**kwargs)
    return list(image.convert("RGB").getpixel((0, 0)))


def gui_test(fps, seconds):
    try:
        import tkinter as tk
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "无法执行 GUI 测试：tkinter 不可用"

    root = None
    try:
        root = tk.Tk()
        root.title("屏幕传输诊断 - Esc 退出")
        root.configure(bg="black")
        root.attributes("-fullscreen", True)
        root.attributes("-topmost", True)
        root.geometry("%dx%d+0+0" % (root.winfo_screenwidth(), root.winfo_screenheight()))
        label = tk.Label(root, bg="black", bd=0, highlightthickness=0)
        label.pack(fill="both", expand=True)
        running = [True]
        root.bind("<Escape>", lambda event: running.__setitem__(0, False))
        root.focus_force()
        root.update()
        time.sleep(0.2)

        info = {
            "fullscreen_geometry": {
                "width": root.winfo_width(),
                "height": root.winfo_height(),
                "x": root.winfo_rootx(),
                "y": root.winfo_rooty(),
                "screen_width": root.winfo_screenwidth(),
                "screen_height": root.winfo_screenheight(),
            },
            "requested_fps": fps,
            "requested_seconds": seconds,
        }
        colors = (
            ("black", (0, 0, 0)),
            ("white", (255, 255, 255)),
            ("red", (255, 0, 0)),
            ("green", (0, 255, 0)),
            ("blue", (0, 0, 255)),
        )
        captures = []
        for name, expected in colors:
            if not running[0]:
                break
            label.configure(bg=name, image="", text="")
            root.update()
            time.sleep(0.15)
            item = {"color": name, "expected_rgb": list(expected)}
            try:
                actual = capture_pixel(root)
                item["captured_rgb"] = actual
                item["max_channel_error"] = max(abs(a - b) for a, b in zip(actual, expected))
            except Exception as exc:
                item["capture_error"] = "%s: %s" % (type(exc).__name__, exc)
            captures.append(item)
        info["color_capture"] = captures

        try:
            import numpy as np
            from PIL import Image, ImageTk

            send, send_error = load_local_module("send")
            if send is not None:
                width, height = send.W, send.H
                canvas = send.build_base()
                payload = os.urandom(send.CHUNK)
                blobs = [
                    send.pack_frame(payload, 0x12345678, i, 2, len(payload))
                    for i in range(2)
                ]

                def next_image(frame_number):
                    return Image.fromarray(send.render(canvas, blobs[frame_number % 2]))
                info["image_source"] = "send.py 实际渲染器"
            else:
                width = root.winfo_screenwidth()
                height = root.winfo_screenheight()
                rng = np.random.RandomState(12345)
                small = rng.randint(0, 2, ((height + 3) // 4, (width + 3) // 4, 3), dtype=np.uint8)
                grid = (small * 255).repeat(4, axis=0).repeat(4, axis=1)[:height, :width]
                images = [Image.fromarray(grid), Image.fromarray(255 - grid)]
                info["image_source"] = "内置网格（%s）" % send_error

                def next_image(frame_number):
                    return images[frame_number % 2]

            info["grid_image_size"] = [width, height]
            frame_target = max(1, int(round(fps * seconds)))
            period = 1.0 / fps
            update_times = []
            late_frames = 0
            count = 0
            started = time.perf_counter()
            next_deadline = started
            while count < frame_target and running[0]:
                photo = ImageTk.PhotoImage(next_image(count))
                label.configure(image=photo, bg="black")
                label.image = photo
                update_start = time.perf_counter()
                root.update()
                update_times.append((time.perf_counter() - update_start) * 1000.0)
                count += 1
                next_deadline += period
                delay = next_deadline - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                else:
                    late_frames += 1
                    next_deadline = time.perf_counter()
            elapsed = time.perf_counter() - started
            info["grid_playback"] = {
                "frames": count,
                "elapsed_seconds": round(elapsed, 4),
                "actual_fps": round(count / elapsed, 3) if elapsed > 0 else 0,
                "late_frames": late_frames,
                "update_mean_ms": round(statistics.mean(update_times), 4) if update_times else None,
                "update_max_ms": round(max(update_times), 4) if update_times else None,
                "completed": count == frame_target,
            }
        except Exception as exc:
            info["grid_playback_error"] = "%s: %s" % (type(exc).__name__, exc)

        capture_errors = sum(1 for item in captures if "capture_error" in item)
        grid = info.get("grid_playback", {})
        status = "ok" if grid.get("completed") else "warn"
        summary = "GUI 实测 %.1f fps；全屏 %dx%d；颜色采点失败 %d/5" % (
            grid.get("actual_fps", 0),
            info["fullscreen_geometry"]["width"],
            info["fullscreen_geometry"]["height"],
            capture_errors,
        )
        return status, info, summary
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "GUI 测试无法运行"
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def recording_test():
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return "skip", {"reason": "ffmpeg 不在 PATH 中"}, "跳过录屏测试"
    display = os.environ.get("DISPLAY")
    if not display:
        return "skip", {"reason": "DISPLAY 未设置"}, "跳过 X11 录屏测试"

    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        root.destroy()
    except Exception as exc:
        return "fail", {"error": "%s: %s" % (type(exc).__name__, exc)}, "无法取得录屏尺寸"

    with tempfile.TemporaryDirectory(prefix="vm_screen_record_") as tmp:
        video = os.path.join(tmp, "record_test.mkv")
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "x11grab", "-framerate", "30",
            "-video_size", "%dx%d" % (width, height),
            "-i", display + "+0,0", "-t", "2",
            "-c:v", "ffv1", "-level", "3", "-pix_fmt", "bgr0", video,
        ]
        result = run_command(command, timeout=30)
        info = {
            "width": width,
            "height": height,
            "display": display,
            "command_without_binary": command[1:],
            "result": result,
        }
        if result["returncode"] != 0 or not os.path.exists(video):
            return "fail", info, "X11 录屏失败"
        info["encoded_bytes"] = os.path.getsize(video)
        probe = shutil.which("ffprobe")
        if probe:
            info["probe"] = run_command([
                probe, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=codec_name,width,height,avg_frame_rate,nb_frames,pix_fmt",
                "-of", "json", video,
            ], timeout=10)
        return "ok", info, "X11 全屏 FFV1 试录通过（2 秒）"


def main():
    parser = argparse.ArgumentParser(description="离线虚拟机环境诊断（不联网、不安装依赖）")
    parser.add_argument("--gui-test", action="store_true", help="短暂全屏显示颜色/网格并测量 Tk 播放")
    parser.add_argument("--record-test", action="store_true", help="用 ffmpeg + x11grab 试录 2 秒屏幕")
    parser.add_argument("--fps", type=float, default=30.0, help="GUI 测试目标帧率，默认 30")
    parser.add_argument("--seconds", type=float, default=2.0, help="GUI 网格测试秒数，默认 2")
    parser.add_argument("-o", "--output", default="vm_test_report.json", help="报告路径")
    args = parser.parse_args()
    if args.fps <= 0 or args.seconds <= 0:
        parser.error("--fps 和 --seconds 必须大于 0")

    report = {
        "schema_version": VERSION,
        "created_at": datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(),
        "test_file": str(Path(__file__).resolve()),
        "options": {
            "gui_test": args.gui_test,
            "record_test": args.record_test,
            "fps": args.fps,
            "seconds": args.seconds,
        },
        "checks": {},
    }
    counts = {"ok": 0, "info": 0, "warn": 0, "fail": 0, "skip": 0}

    def add(name, function, *function_args):
        print("正在检查 %s ..." % name, flush=True)
        try:
            status, data, summary = function(*function_args)
        except Exception as exc:
            status = "fail"
            data = {"error": "%s: %s" % (type(exc).__name__, exc)}
            summary = "诊断项自身发生异常"
        counts[status] += 1
        report["checks"][name] = {"status": status, "summary": summary, "data": data}
        print("[%-4s] %s：%s" % (status.upper(), name, summary), flush=True)

    add("系统与虚拟化", system_info)
    add("Python", python_info)
    add("Python 依赖", dependency_info)
    add("显示环境", display_environment)
    add("Tk 屏幕", tk_screen_info)
    add("ffmpeg 与录屏能力", tool_info)
    add("FFV1 编解码", ffmpeg_codec_test)
    add("send/recv 协议与性能", protocol_test)
    if args.gui_test:
        add("全屏 GUI 实测", gui_test, args.fps, args.seconds)
    else:
        add("全屏 GUI 实测", lambda: ("skip", {"reason": "未指定 --gui-test"}, "未执行；建议有桌面时加 --gui-test"))
    if args.record_test:
        add("实际录屏", recording_test)
    else:
        add("实际录屏", lambda: ("skip", {"reason": "未指定 --record-test"}, "未执行；需要验证录屏时加 --record-test"))

    report["summary"] = {
        "counts": counts,
        "note": "fail 表示该项不可用或测试失败；skip 表示未执行。请把完整 JSON 报告发回。",
    }
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(str(output), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("\n诊断完成：%s" % counts)
    print("报告文件：%s" % output)
    print("请把这份 JSON 文件完整发回；其中不包含桌面截图、文件内容或完整环境变量。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
