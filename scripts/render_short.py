#!/usr/bin/env python3
import json, math, os, subprocess, sys, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

if len(sys.argv) != 3:
    raise SystemExit("Usage: render_short.py content.json output.mp4")
src, out = Path(sys.argv[1]), Path(sys.argv[2])
data = json.loads(src.read_text(encoding="utf-8"))
title = str(data.get("title", "Raaznama")).strip()
narration = str(data.get("narration", "")).strip()
scenes = data.get("scenes", [])
if not narration or not isinstance(scenes, list) or len(scenes) < 4:
    raise SystemExit("JSON must contain narration and at least 4 scenes.")
if not (30 <= len(narration.split()) <= 125):
    raise SystemExit("Narration must contain 30–125 space-separated words; revise to fit 30–60 seconds.")
out.parent.mkdir(parents=True, exist_ok=True)
work = Path("render_tmp")
work.mkdir(exist_ok=True)
font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
if not Path(font_path).exists():
    candidates = list(Path("/usr/share/fonts").rglob("*Devanagari*Regular*.ttf"))
    if not candidates:
        raise SystemExit("Noto Devanagari font not found.")
    font_path = str(candidates[0])
font = ImageFont.truetype(font_path, 58)
small = ImageFont.truetype(font_path, 34)
title_font = ImageFont.truetype(font_path, 70)

def wrap(draw, text, fnt, max_width):
    words, lines, line = str(text).split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textbbox((0,0), trial, font=fnt)[2] <= max_width:
            line = trial
        else:
            if line: lines.append(line)
            line = word
    if line: lines.append(line)
    return lines

# Free Hindi speech synthesis. Fail clearly if this runner lacks the Hindi voice.
subprocess.run(["espeak-ng", "--voices=hi"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
audio = work / "narration.wav"
subprocess.run(["espeak-ng", "-v", "hi", "-s", "145", "-a", "165", "-w", str(audio), narration], check=True)
probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio)], text=True)
duration = float(probe.strip())
if duration < 25 or duration > 62:
    raise SystemExit(f"Voiceover duration {duration:.1f}s is outside the 25–62s render tolerance; revise narration.")
scene_count = len(scenes)
segment = duration / scene_count
files = []
for i, scene in enumerate(scenes, 1):
    caption = str(scene.get("caption", "")).strip()
    if not caption: raise SystemExit(f"Scene {i} has no caption.")
    im = Image.new("RGB", (1080,1920), (12,18,34))
    px = im.load()
    for y in range(1920):
        t = y/1920
        col = (int(12+20*t), int(18+13*t), int(34+35*t))
        for x in range(1080): px[x,y] = col
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((64,90,1016,1830), radius=42, outline=(185,145,78), width=4)
    d.text((100,140), "RAAZNAMA OFFICIAL", font=small, fill=(226,197,135))
    d.text((930,140), f"{i:02d}/{scene_count:02d}", font=small, fill=(226,197,135), anchor="ra")
    d.line((100,220,980,220), fill=(185,145,78), width=3)
    y = 430
    for line in wrap(d, title, title_font, 850)[:3]:
        d.text((540,y), line, font=title_font, fill=(250,239,214), anchor="mm", align="center")
        y += 100
    d.rounded_rectangle((105,850,975,1390), radius=36, fill=(25,38,63), outline=(90,113,145), width=3)
    lines = wrap(d, caption, font, 770)
    line_height = 88
    total_h = len(lines)*line_height
    y = 1120-total_h/2
    for line in lines:
        d.text((540,y), line, font=font, fill=(255,255,255), anchor="mm", align="center")
        y += line_height
    d.text((540,1660), "हर कहानी के पीछे छिपा एक राज़", font=small, fill=(226,197,135), anchor="mm")
    p = work / f"scene_{i:02d}.png"
    im.save(p)
    files.append((p, segment))
concat = work / "slides.txt"
with concat.open("w", encoding="utf-8") as f:
    for p, sec in files:
        f.write(f"file '{p.resolve()}'\n")
        f.write(f"duration {sec:.4f}\n")
    f.write(f"file '{files[-1][0].resolve()}'\n")
# H.264 vertical video, narration audio, no external copyrighted media.
cmd = ["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-i",str(audio),
       "-vf","scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
       "-c:v","libx264","-preset","veryfast","-r","30","-c:a","aac","-b:a","128k",
       "-shortest","-movflags","+faststart",str(out)]
subprocess.run(cmd, check=True)
final_duration = float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(out)], text=True).strip())
if not (30 <= final_duration <= 60):
    raise SystemExit(f"Rendered video duration {final_duration:.1f}s is not a valid Short.")
print(f"SUCCESS: {out} ({final_duration:.1f}s)")
