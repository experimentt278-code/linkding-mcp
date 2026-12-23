#!/usr/bin/env python3
"""Render the captured MCP session output as a short terminal video.

Input: /tmp/demo_out.txt (the real stdout of tests/demo_session.py)
Output: demo.mp4 and demo_poster.png
"""

import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BG = (13, 17, 23)
BAR = (22, 27, 34)
FG = (201, 209, 217)
DIM = (110, 118, 129)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
RED = (248, 81, 73)
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
FONT_B = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 15)
TITLE = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)

raw = Path("/tmp/demo_out.txt").read_text().rstrip("\n").splitlines()
lines = ["$ python3 tests/demo_session.py", ""]
for ln in raw:
    if len(ln) > 104:
        lines.extend(textwrap.wrap(ln, 104, subsequent_indent="      "))
    else:
        lines.append(ln)

LH, TOP, LEFT = 21, 84, 28
FRAMES_PER_LINE, FRAMES_BLANK = 9, 15
OUT = Path("/workspace/mcp-linkding")


def color_for(line: str):
    if line.startswith("["):
        return BLUE, FONT_B
    if "status: created" in line or "status: archived" in line or line.startswith("protocol session"):
        return GREEN, FONT
    if "does not match" in line or "error" in line.lower() and "no error" not in line:
        return RED, FONT
    return FG, FONT


def draw_frame(shown):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 46], fill=BAR)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([20 + i * 22, 17, 32 + i * 22, 29], fill=c)
    d.text((96, 15), "MCP client session  ·  linkding-mcp  ·  real tool calls, stub Linkding API",
           font=TITLE, fill=DIM)
    y = TOP
    max_lines = (H - TOP - 24) // LH
    shown = shown[-max_lines:]
    for line in shown:
        col, font = color_for(line)
        d.text((LEFT, y), line, font=font, fill=col)
        y += LH
        if y > H - 24:
            break
    return img


frames_dir = Path("/tmp/mcp_frames")
frames_dir.mkdir(exist_ok=True)
for f in frames_dir.glob("*.png"):
    f.unlink()

idx = 0
for n in range(1, len(lines) + 1):
    img = draw_frame(lines[:n])
    hold = FRAMES_BLANK if not lines[n - 1].strip() else FRAMES_PER_LINE
    img.save(frames_dir / f"{idx:05d}.png")
    idx += 1
    for _ in range(hold - 1):
        img.save(frames_dir / f"{idx:05d}.png")
        idx += 1
img.save(OUT / "demo_poster.png")

subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error", "-framerate", "24",
    "-i", str(frames_dir / "%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-movflags", "+faststart", str(OUT / "demo.mp4"),
], check=True)
print("frames:", idx, "video:", OUT / "demo.mp4")
