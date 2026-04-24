#!/usr/bin/env python3
"""纯 Python 太阳系公转模拟，导出 AVI 视频。"""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path

PLANETS = [
    # 名称, 轨道半径(AU), 公转周期(地球年), RGB, 半径(px)
    ("Mercury", 0.39, 0.241, (181, 181, 181), 2),
    ("Venus", 0.72, 0.615, (217, 160, 102), 3),
    ("Earth", 1.00, 1.000, (79, 163, 255), 3),
    ("Mars", 1.52, 1.881, (214, 106, 79), 3),
    ("Jupiter", 5.20, 11.86, (217, 195, 154), 5),
    ("Saturn", 9.54, 29.46, (224, 210, 159), 4),
    ("Uranus", 19.19, 84.01, (137, 210, 220), 4),
    ("Neptune", 30.06, 164.8, (88, 117, 255), 4),
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="模拟太阳系运行并保存为 AVI 视频")
    parser.add_argument("--output", type=Path, default=Path("solar_system.avi"), help="输出视频路径")
    parser.add_argument("--width", type=int, default=420, help="视频宽度")
    parser.add_argument("--height", type=int, default=420, help="视频高度")
    parser.add_argument("--fps", type=int, default=24, help="视频帧率")
    parser.add_argument("--frames", type=int, default=360, help="总帧数")
    parser.add_argument("--cycles", type=float, default=2.0, help="海王星运行周期数（至少 2）")
    return parser


def put_pixel(frame: bytearray, width: int, height: int, x: int, y: int, rgb: tuple[int, int, int]) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    row = height - 1 - y  # AVI 的 DIB 像素按自底向上存储
    idx = (row * width + x) * 3
    r, g, b = rgb
    frame[idx] = b
    frame[idx + 1] = g
    frame[idx + 2] = r


def draw_filled_circle(
    frame: bytearray,
    width: int,
    height: int,
    cx: float,
    cy: float,
    radius: int,
    rgb: tuple[int, int, int],
) -> None:
    x0 = int(cx)
    y0 = int(cy)
    rr = radius * radius
    for dy in range(-radius, radius + 1):
        y = y0 + dy
        span = int(math.sqrt(max(rr - dy * dy, 0)))
        for dx in range(-span, span + 1):
            put_pixel(frame, width, height, x0 + dx, y, rgb)


def draw_orbits(frame: bytearray, width: int, height: int, center: tuple[int, int], scale: float) -> None:
    cx, cy = center
    for _, radius_au, _, _, _ in PLANETS:
        radius_px = radius_au * scale
        for deg in range(0, 360, 2):
            a = math.radians(deg)
            x = int(cx + radius_px * math.cos(a))
            y = int(cy + radius_px * math.sin(a))
            put_pixel(frame, width, height, x, y, (60, 60, 60))


def generate_frame(width: int, height: int, t_years: float, total_years: float) -> bytearray:
    frame = bytearray(width * height * 3)
    center = (width // 2, height // 2)

    margin = 20
    max_radius = max(p[1] for p in PLANETS)
    scale = (min(width, height) / 2 - margin) / max_radius

    draw_orbits(frame, width, height, center, scale)

    cx, cy = center
    draw_filled_circle(frame, width, height, cx, cy, 6, (255, 215, 0))

    # 尾迹时长：占总时长 3%
    trail_span = total_years * 0.03
    trail_steps = 24

    for _, radius_au, period, color, body_r in PLANETS:
        radius_px = radius_au * scale

        for i in range(trail_steps):
            back_t = t_years - trail_span * (trail_steps - i) / trail_steps
            if back_t < 0:
                continue
            angle = 2 * math.pi * back_t / period
            tx = cx + radius_px * math.cos(angle)
            ty = cy + radius_px * math.sin(angle)
            fade = 0.25 + 0.75 * (i / trail_steps)
            faded = tuple(int(c * fade) for c in color)
            draw_filled_circle(frame, width, height, tx, ty, max(1, body_r - 1), faded)

        angle = 2 * math.pi * t_years / period
        x = cx + radius_px * math.cos(angle)
        y = cy + radius_px * math.sin(angle)
        draw_filled_circle(frame, width, height, x, y, body_r, color)

    return frame


def pack_avi(frames: list[bytes], width: int, height: int, fps: int, output: Path) -> None:
    row_stride = width * 3
    padding = (4 - (row_stride % 4)) % 4
    frame_size = (row_stride + padding) * height

    movi_data = bytearray()
    frame_offsets: list[int] = []

    for raw in frames:
        padded = bytearray()
        for row in range(height):
            start = row * row_stride
            end = start + row_stride
            padded.extend(raw[start:end])
            if padding:
                padded.extend(b"\x00" * padding)

        frame_offsets.append(len(movi_data) + 4)  # 相对 movi 数据区偏移
        movi_data.extend(b"00db")
        movi_data.extend(struct.pack("<I", len(padded)))
        movi_data.extend(padded)
        if len(padded) % 2 == 1:
            movi_data.extend(b"\x00")

    microsec_per_frame = int(1_000_000 / fps)
    max_bytes_per_sec = frame_size * fps

    avih = struct.pack(
        "<IIIIIIIIII4I",
        microsec_per_frame,
        max_bytes_per_sec,
        0,
        0x10,
        len(frames),
        0,
        1,
        frame_size,
        width,
        height,
        0,
        0,
        0,
        0,
    )

    strh = struct.pack(
        "<4s4sIHHIIIIIIIIhhhh",
        b"vids",
        b"DIB ",
        0,
        0,
        0,
        0,
        1,
        fps,
        0,
        len(frames),
        frame_size,
        0xFFFFFFFF,
        0,
        0,
        0,
        width,
        height,
    )

    strf = struct.pack(
        "<IIIHHIIIIII",
        40,
        width,
        height,
        1,
        24,
        0,
        frame_size,
        0,
        0,
        0,
        0,
    )

    def chunk(tag: bytes, payload: bytes) -> bytes:
        pad = b"\x00" if len(payload) % 2 else b""
        return tag + struct.pack("<I", len(payload)) + payload + pad

    strl = b"LIST" + struct.pack("<I", 4 + len(chunk(b"strh", strh)) + len(chunk(b"strf", strf))) + b"strl" + chunk(b"strh", strh) + chunk(b"strf", strf)
    hdrl_payload = b"hdrl" + chunk(b"avih", avih) + strl
    hdrl = b"LIST" + struct.pack("<I", len(hdrl_payload)) + hdrl_payload

    movi_payload = b"movi" + bytes(movi_data)
    movi = b"LIST" + struct.pack("<I", len(movi_payload)) + movi_payload

    idx_entries = bytearray()
    for off in frame_offsets:
        idx_entries.extend(struct.pack("<4sIII", b"00db", 0x10, off, frame_size))
    idx1 = chunk(b"idx1", bytes(idx_entries))

    riff_payload = b"AVI " + hdrl + movi + idx1
    avi = b"RIFF" + struct.pack("<I", len(riff_payload)) + riff_payload

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(avi)


def main() -> None:
    args = build_parser().parse_args()
    cycles = max(2.0, args.cycles)

    max_period = max(p[2] for p in PLANETS)
    total_years = max_period * cycles

    frames: list[bytes] = []
    for i in range(args.frames):
        t = total_years * (i / (args.frames - 1))
        frames.append(bytes(generate_frame(args.width, args.height, t, total_years)))

    pack_avi(frames, args.width, args.height, args.fps, args.output)

    duration = args.frames / args.fps
    print(f"已生成视频: {args.output}")
    print(f"分辨率: {args.width}x{args.height}, 帧率: {args.fps}fps, 时长: {duration:.2f}s")
    print(f"模拟总时长: {total_years:.1f}年（海王星 {cycles:g} 个周期）")


if __name__ == "__main__":
    main()
