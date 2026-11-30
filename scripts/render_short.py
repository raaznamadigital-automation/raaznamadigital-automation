#!/usr/bin/env python3
import json, os, subprocess, sys, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

src, out = Path(sys.argv[1]), Path(sys.argv[2])
data = json.loads(src.read_text(encoding="utf-8"))
title, narration, scenes = data["title"], data["narration"], data["scenes"]
if len(scenes) < 5 or not narration:
    raise SystemExit("Need narration and at least five scenes.")
work = Path("render_tmp"); work.mkdir(exist_ok=True)
font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
if not Path(font_path).exists():
    font_path = str(next(Path("/usr/share/fonts").rglob("*Devanagari*Regular*.ttf")))
font = ImageFont.truetype(font_path, 56)
small = ImageFont.truetype(font_path, 32)
def commons_image(query, dest):
    params = urllib.parse.urlencode({"action":"query","format":"json","generator":"search","gsrsearch":query+" filetype:bitmap","gsrnamespace":6,"gsrlimit":8,"prop":"imageinfo","iiprop":"url","iiurlwidth":1200})
    req = urllib.request.Request("https://commons.wikimedia.org/w/api.php?"+params, headers={"User-Agent":"RaaznamaShortRenderer/1.0 (educational video; contact: creator)"})
    try:
        obj = json.loads(urllib.request.urlopen(req, timeout=18).read())
        pages = list(obj.get("query",{}).get("pages",{}).values())
        for page in pages:
            info = page.get("imageinfo", [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if url and any(x in url.lower() for x in (".jpg",".jpeg",".png",".webp")):
                request = urllib.request.Request(url, headers={"User-Agent":"RaaznamaShortRenderer/1.0"})
                raw = urllib.request.urlopen(request, timeout=25).read()
                dest.write_bytes(raw)
                return True
    except Exception as e:
        print("Commons lookup failed:", query, str(e)[:160])
    return False
def wrap(draw, text, fnt, maxw):
    words, lines, line = str(text).split(), [], ""
    for word in words:
        trial=(line+" "+word).strip()
        if draw.textbbox((0,0),trial,font=fnt)[2] <= maxw: line=trial
        else:
            if line: lines.append(line)
            line=word
    if line: lines.append(line)
    return lines
audio=work/"voice.wav"
subprocess.run(["espeak-ng","-v","hi","-s","132","-a","175","-w",str(audio),narration],check=True)
dur=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(audio)],text=True).strip())
if not 30 <= dur <= 60: raise SystemExit(f"Voiceover is {dur:.1f}s; target 30–60s.")
slides=[]
for i,scene in enumerate(scenes,1):
    query=scene.get("visual","underwater archaeology ancient Indian pottery")
    photo=work/f"photo_{i}.jpg"
    got=commons_image(query,photo)
    if got:
        try:
            im=Image.open(photo).convert("RGB")
            iw,ih=im.size; scale=max(1080/iw,1920/ih)
            im=im.resize((int(iw*scale),int(ih*scale)))
            x=(im.width-1080)//2; y=(im.height-1920)//2
            im=im.crop((x,y,x+1080,y+1920))
            im=ImageEnhance.Brightness(im).enhance(.58)
        except Exception: got=False
    if not got:
        im=Image.new("RGB",(1080,1920),(11,20,38))
    # cinematic dark gradient and branded title/caption overlay
    overlay=Image.new("RGBA",(1080,1920),(0,0,0,0)); d=ImageDraw.Draw(overlay)
    for y in range(1050,1920):
        alpha=int(25+(y-1050)/870*205)
        d.line((0,y,1080,y),fill=(4,9,20,alpha))
    d.rounded_rectangle((55,70,1025,1850),radius=36,outline=(206,169,104,210),width=3)
    d.text((95,115),"RAAZNAMA OFFICIAL",font=small,fill=(244,211,150,255))
    d.text((980,115),f"{i:02d}/{len(scenes):02d}",font=small,fill=(244,211,150,255),anchor="ra")
    cap=scene["caption"]
    lines=wrap(d,cap,font,850)
    y=1450-(len(lines)*82)//2
    for line in lines:
        d.text((540,y),line,font=font,fill=(255,255,255,255),anchor="mm",stroke_width=2,stroke_fill=(0,0,0,210))
        y+=82
    d.text((540,1740),"RAAZ • RAHASYA • HAQEEQAT",font=small,fill=(244,211,150,255),anchor="mm")
    im=Image.alpha_composite(im.convert("RGBA"),overlay).convert("RGB")
    p=work/f"scene_{i:02d}.jpg"; im.save(p,quality=91); slides.append(p)
# Create gentle push-in motion on each image and concatenate.
seg=dur/len(slides); clips=[]
for i,p in enumerate(slides):
    clip=work/f"clip_{i:02d}.mp4"; clips.append(clip)
    vf=f"scale=1200:2134,zoompan=z='min(zoom+0.0008,1.08)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,trim=duration={seg:.4f},setpts=PTS-STARTPTS,format=yuv420p"
    subprocess.run(["ffmpeg","-y","-loop","1","-i",str(p),"-vf",vf,"-t",f"{seg:.4f}","-an","-c:v","libx264","-preset","veryfast","-r","30",str(clip)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
concat=work/"clips.txt"
concat.write_text("".join(f"file '{p.resolve()}'\n" for p in clips),encoding="utf-8")
out.parent.mkdir(parents=True,exist_ok=True)
subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(out)],check=True)
final=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(out)],text=True).strip())
if not 30 <= final <= 60: raise SystemExit(f"Final duration {final:.1f}s invalid.")
print(f"SUCCESS: {out} {final:.1f}s; Wikimedia Commons visual assets used where available.")
