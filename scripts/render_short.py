#!/usr/bin/env python3
import json, os, re, time, hashlib, subprocess, sys, urllib.parse, urllib.request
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
font = ImageFont.truetype(font_path, 56, layout_engine=ImageFont.Layout.RAQM)
small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
used_visual_hashes = set()
def commons_image(query, dest, direct_url=None):
    if direct_url:
        headers={"User-Agent":"RaaznamaOfficialShorts/1.4 (educational video; Wikimedia Commons attribution in description)"}
        raw=None
        last_error=None
        # Wikimedia may rate-limit GitHub-hosted runners. Retry once, then use
        # a public image proxy as a transport fallback for the same verified URL.
        for attempt in range(2):
            try:
                req=urllib.request.Request(direct_url,headers=headers)
                raw=urllib.request.urlopen(req,timeout=25).read()
                break
            except Exception as e:
                last_error=e
                print("Direct image retry",attempt+1,"failed:",str(e)[:160])
                time.sleep(2*(attempt+1))
        if raw is None:
            proxy="https://images.weserv.nl/?url="+urllib.parse.quote(direct_url.replace("https://",""),safe="/%()")
            try:
                req=urllib.request.Request(proxy,headers=headers)
                raw=urllib.request.urlopen(req,timeout=35).read()
                print("IMAGE TRANSPORT FALLBACK: weserv proxy for",query)
            except Exception as e:
                raise SystemExit("Verified image URL unavailable after retry and proxy fallback: "+query+" | "+str(e)[:180]) from last_error
        tmp=dest.with_suffix(".download"); tmp.write_bytes(raw)
        test=Image.open(tmp).convert("RGB")
        if test.width<650 or test.height<400 or len(raw)<20000:
            tmp.unlink(missing_ok=True)
            raise SystemExit("Direct source image failed size/quality validation: "+query)
        tmp.replace(dest)
        print("VISUAL OK: NASA source image |",query,"| source:",direct_url)
        return True
    # Relevant, distinct photographic assets only. Reject PDFs, diagrams and
    # generic fallback images that previously produced irrelevant scenes.
    stop = {"and","the","for","with","from","near","photo","photograph","image","file","of","in","a","an"}
    tokens = [x for x in re.findall(r"[a-z0-9]+", query.lower()) if x not in stop]
    searches = [query, " ".join(tokens[:3])]
    blocked = ("report","journal","archive","book","volume","pdf","thesis","paper",
               "architecture","diagram","map","chart","plan","drawing","scan","djvu",
               "dissertation","catalogue","catalog","poster","logo")
    candidates = []
    # First try Openverse's openly-licensed image index. This is an independent
    # source, so a Wikimedia Commons 429 does not stop the render.
    for term in dict.fromkeys(searches):
        params = urllib.parse.urlencode({
            "q":term,"page_size":30,"license_type":"commercial",
            "category":"photograph","mature":"false"
        })
        req = urllib.request.Request(
            "https://api.openverse.org/v1/images/?"+params,
            headers={"User-Agent":"RaaznamaOfficialShorts/1.2 (educational video)"}
        )
        try:
            obj=json.loads(urllib.request.urlopen(req,timeout=20).read())
            for item in obj.get("results",[]):
                name=item.get("title","")
                tags=" ".join(t.get("name","") for t in item.get("tags",[]))
                searchable=(name+" "+tags).lower()
                score=sum(1 for token in tokens if token in searchable)
                url=item.get("url") or item.get("thumbnail")
                if url and score >= 2 and not any(word in name.lower() for word in blocked):
                    meta={"title":name,"license":item.get("license",""),
                          "license_url":item.get("license_url",""),
                          "attribution":item.get("attribution",""),
                          "landing":item.get("foreign_landing_url","")}
                    candidates.append((score+2,meta,url))
        except Exception as e:
            print("Openverse lookup failed:",term,str(e)[:120])
        time.sleep(1.0)
    for term in dict.fromkeys(searches):
        time.sleep(1.6)  # respect Wikimedia Commons API throttling
        params = urllib.parse.urlencode({
            "action":"query","format":"json","generator":"search","gsrsearch":term,
            "gsrnamespace":6,"gsrlimit":30,"prop":"imageinfo",
            "iiprop":"url|mime|size","iiurlwidth":1600
        })
        req = urllib.request.Request(
            "https://commons.wikimedia.org/w/api.php?"+params,
            headers={"User-Agent":"RaaznamaOfficialShorts/1.2 (educational video)"}
        )
        try:
            obj=json.loads(urllib.request.urlopen(req,timeout=15).read())
            for page in obj.get("query",{}).get("pages",{}).values():
                name=page.get("title","").lower()
                if any(word in name for word in blocked):
                    continue
                info=page.get("imageinfo",[{}])[0]
                url=info.get("thumburl") or info.get("url")
                if not url or info.get("mime") not in ("image/jpeg","image/png","image/webp"):
                    continue
                score=sum(1 for token in tokens if token in name)
                candidates.append((score,page,url))
        except Exception as e:
            print("Commons lookup failed:",term,str(e)[:120])
    # Only accept a meaningful title match; do not reuse the same image twice.
    candidates.sort(key=lambda x:x[0],reverse=True)
    for score,page,url in candidates:
        if score < 1:
            continue
        try:
            request=urllib.request.Request(url,headers={"User-Agent":"RaaznamaOfficialShorts/1.2"})
            raw=urllib.request.urlopen(request,timeout=15).read()
            digest=hashlib.sha256(raw).hexdigest()
            if digest in used_visual_hashes or len(raw)<25000:
                continue
            tmp=dest.with_suffix(".download"); tmp.write_bytes(raw)
            test=Image.open(tmp).convert("RGB")
            if test.width<700 or test.height<400:
                tmp.unlink(missing_ok=True); continue
            # Reject near-blank / low-information images.
            import statistics
            if min(statistics.pstdev(test.getchannel(ch).getdata()) for ch in range(3)) < 8:
                tmp.unlink(missing_ok=True); continue
            test.verify()
            tmp.replace(dest); used_visual_hashes.add(digest)
            print("VISUAL OK:",page.get("title","")[:100],"relevance",score)
            if page.get("license"):
                print("IMAGE CREDIT:",page.get("title","")[:100],
                      "| license:",page.get("license"),page.get("license_url",""),
                      "| attribution:",page.get("attribution",""),
                      "| source:",page.get("landing",""))
            return True
        except Exception:
            try: tmp.unlink(missing_ok=True)
            except Exception: pass
    print("VISUAL MISSING / IRRELEVANT:",query)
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
audio=work/"voice.mp3"
# Try free neural Hindi TTS first; if its websocket is unavailable, fall back to local eSpeak NG.
tts=subprocess.run([
    sys.executable,"-m","edge_tts",
    "--voice","hi-IN-MadhurNeural",
    "--rate","-5%","--volume","+8%",
    "--text",narration,"--write-media",str(audio)
],check=False)
if tts.returncode != 0 or not audio.exists() or audio.stat().st_size < 10000:
    audio=work/"voice.wav"
    subprocess.run(["espeak-ng","-v","hi","-s","145","-w",str(audio),narration],check=True)
    print("AUDIO FALLBACK: local eSpeak NG Hindi voice")
dur=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(audio)],text=True).strip())
if not 30 <= dur <= 60: raise SystemExit(f"Voiceover is {dur:.1f}s; target 30–60s.")
slides=[]
missing_visuals=0
for i,scene in enumerate(scenes,1):
    query=scene.get("visual","underwater archaeology ancient Indian pottery")
    photo=work/f"photo_{i}.jpg"
    got=commons_image(query,photo,scene.get("image_url"))
    if got:
        try:
            im=Image.open(photo).convert("RGB")
            iw,ih=im.size; scale=max(1080/iw,1920/ih)
            im=im.resize((int(iw*scale),int(ih*scale)))
            x=(im.width-1080)//2; y=(im.height-1920)//2
            im=im.crop((x,y,x+1080,y+1920))
            im=ImageEnhance.Brightness(im).enhance(.70)
        except Exception: got=False
    if not got:
        missing_visuals += 1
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
        d.text((540,y),line,font=font,fill=(255,255,255,255),anchor="mm",stroke_width=2,stroke_fill=(0,0,0,210),language="hi")
        y+=82
    d.text((540,1740),"UNSEEN  •  UNTOLD  •  UNKNOWN",font=small,fill=(244,211,150,255),anchor="mm")
    im=Image.alpha_composite(im.convert("RGBA"),overlay).convert("RGB")
    p=work/f"scene_{i:02d}.jpg"; im.save(p,quality=91); slides.append(p)
# Stop instead of silently shipping empty navy slides.
if missing_visuals:
    raise SystemExit(f"QUALITY GATE FAILED: {missing_visuals}/{len(scenes)} scenes have no verified photo. No MP4 will be published.")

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
