"""Build example visuals from real video2ai output (TIMELINE.md, frames/, ocr/, transcript.json).

Requires ffmpeg with libvpx-vp9 and libx264 encoders. Usage:
  python examples/make_visuals.py sbs OUTDIR STAMPS DEST TITLE
  python examples/make_visuals.py walkthrough OUTDIR VIDEO START LENGTH SPEED DEST_PREFIX
"""
import json, re, subprocess, sys, os, shutil, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

def F(sz, bold=False, mono=False):
    family = "DejaVuSansMono" if mono else "DejaVuSans"
    names = [family + ("-Bold" if bold else "") + ".ttf"]
    if bold:
        names.append(family + "Bold.ttf")
    names.extend(["arialbd.ttf" if bold else "arial.ttf", "consola.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, sz)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:
        return ImageFont.load_default()

BG=(15,17,22); PANEL=(26,29,38); INK=(236,238,244); MUTE=(150,158,175); ACC=(255,170,64); CYAN=(110,200,255); GRN=(130,220,150)

def hms(t): return f"{int(t//3600):02d}:{int(t%3600//60):02d}:{int(t%60):02d}"
def fname(t): return hms(t).replace(":", "-")

def parse_timeline(tl):
    ev=[]; cur=None
    for ln in Path(tl).read_text(encoding="utf-8").splitlines():
        m=re.match(r"\[(\d\d):(\d\d):(\d\d)\] (FRAME|SPEECH)\s+(.*)", ln)
        if m:
            t=int(m[1])*3600+int(m[2])*60+int(m[3])
            cur={"t":t,"kind":m[4],"text":m[5].strip(),"ocr":[]}; ev.append(cur); continue
        if cur and cur["kind"]=="FRAME" and ln.startswith("            ") and "SCREEN TEXT" not in ln and ln.strip():
            cur["ocr"].append(ln.strip())
    return ev

def wrap(d, text, font, width):
    out=[]; line=""
    for w in text.split():
        t=(line+" "+w).strip()
        if d.textlength(t,font=font)<=width: line=t
        else: out.append(line); line=w
    if line: out.append(line)
    return out

def sidebyside(outdir, stamps, dest, title):
    outdir=Path(outdir); segs=json.loads((outdir/"transcript.json").read_text())["segments"]
    W=1600; rowh=360; head=86; pad=16
    img=Image.new("RGB",(W,head+len(stamps)*(rowh+pad)+pad),BG); d=ImageDraw.Draw(img)
    d.text((pad,18),title,font=F(30,True),fill=INK)
    d.text((pad,58),"Left: a real frame the tool pulled out.   Middle: the words it read off that frame (OCR).   Right: what was being said at that moment.",font=F(17),fill=MUTE)
    for i,t in enumerate(stamps):
        y=head+i*(rowh+pad)
        fr=Image.open(outdir/"frames"/f"{fname(t)}.jpg").convert("RGB"); fr=fr.resize((640,360),Image.LANCZOS)
        img.paste(fr,(pad,y))
        ocrp=outdir/"ocr"/f"{fname(t)}.txt"; ocr=ocrp.read_text(encoding="utf-8") if ocrp.exists() else "(no text found on this frame)"
        x2=pad+640+pad; w2=330
        d.rectangle([x2,y,x2+w2,y+360],fill=PANEL); d.text((x2+14,y+10),f"SCREEN TEXT  ({hms(t)})",font=F(16,True),fill=ACC)
        yy=y+42
        for ln in ocr.splitlines()[:9]:
            for w in wrap(d,ln,F(20,True,True),w2-28)[:2]:
                d.text((x2+14,yy),w,font=F(20,True,True),fill=INK); yy+=28
        x3=x2+w2+pad; w3=W-x3-pad
        d.rectangle([x3,y,x3+w3,y+360],fill=PANEL); d.text((x3+14,y+10),"SPEECH nearby",font=F(16,True),fill=CYAN)
        near=[s for s in segs if t-4<=s["start"]<=t+6][:6]; yy=y+42
        if not near: d.text((x3+14,yy),"(no speech at this moment)",font=F(18),fill=MUTE)
        for s in near:
            d.text((x3+14,yy),f"[{hms(s['start'])}]",font=F(16,True,True),fill=GRN); yy+=24
            for w in wrap(d,s["text"],F(19),w3-28)[:3]:
                d.text((x3+14,yy),w,font=F(19),fill=INK); yy+=26
            yy+=8
    img.save(dest); print("wrote",dest,img.size)

def walkthrough(outdir, src_video, start, length, speed, dest_prefix, fps=15):
    outdir=Path(outdir); ev=[e for e in parse_timeline(outdir/"TIMELINE.md") if start<=e["t"]<start+length]
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg is required but was not found on PATH")
    with tempfile.TemporaryDirectory() as scratch:
        tmp=Path(scratch)
        subprocess.run([ffmpeg,"-y","-v","error","-ss",str(start),"-t",str(length),"-i",src_video,"-vf",f"setpts=PTS/{speed},fps={fps},scale=640:360:flags=lanczos","-q:v","3",str(tmp/"%04d.jpg")],check=True)
        n=len(list(tmp.glob("*.jpg"))); W,H=1280,720
        # pre-layout timeline lines: (t, color, text)
        lines=[]
        mono=F(17,False,True); tmpd=ImageDraw.Draw(Image.new("RGB",(10,10)))
        for e in ev:
            if e["kind"]=="FRAME":
                lines.append((e["t"],ACC,f"[{hms(e['t'])}] FRAME  {e['text'].split()[0].split('/')[-1]}"))
                if e["ocr"]:
                    lines.append((e["t"],MUTE,"           SCREEN TEXT:"))
                    for o in e["ocr"][:4]:
                        for w in wrap(tmpd,o,mono,590-30)[:1]: lines.append((e["t"],INK,"           "+w))
            else:
                ws=wrap(tmpd,e["text"],mono,540-19*10.4)
                lines.append((e["t"],CYAN,f"[{hms(e['t'])}] SPEECH  {ws[0]}"))
                for w in ws[1:]: lines.append((e["t"],CYAN,"                  "+w))
        caps=[(0.0,"1  The tool watches the video"),(0.22,"2  Speech becomes text, with timestamps"),(0.5,"3  Words on screen are read (OCR)"),(0.78,"4  One timeline an AI can read")]
        proc=subprocess.Popen([ffmpeg,"-y","-v","error","-f","image2pipe","-framerate",str(fps),"-i","-","-c:v","libvpx-vp9","-b:v","0","-crf","34","-pix_fmt","yuv420p","-row-mt","1","-threads","2",dest_prefix+".webm"],stdin=subprocess.PIPE)
        first=None
        try:
          for i in range(n):
            clock=start+(i/fps)*speed
            im=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(im)
            d.rectangle([0,0,W,70],fill=(22,25,34)); d.text((24,16),"It turns a video into text and pictures an AI can read",font=F(32,True),fill=INK)
            v=Image.open(tmp/f"{i+1:04d}.jpg"); im.paste(v,(24,100))
            d.rectangle([24,100,24+640,100+360],outline=(60,66,84),width=2)
            d.text((24,468),"THE VIDEO  (NASA, public domain, shown at 2x)",font=F(15,True),fill=MUTE)
            d.rounded_rectangle([24+500,100+8,24+632,100+44],radius=8,fill=(0,0,0)); d.text((24+512,100+13),hms(clock),font=F(22,True,True),fill=ACC)
            frac=i/n; cap=[c for c in caps if frac>=c[0]][-1][1]
            d.rounded_rectangle([24,520,664,590],radius=10,fill=PANEL); d.text((44,540),cap,font=F(25,True),fill=GRN)
            d.text((24,610),"Real output of video2ai: the right side is the tool's own",font=F(17),fill=MUTE); d.text((24,634),"TIMELINE.md, revealed as the video reaches each line.",font=F(17),fill=MUTE)
            d.text((24,676),"video2ai is MIT licensed and runs on your own machine",font=F(15),fill=(95,102,120))
            # timeline pane
            px=690; d.rectangle([px,100,W-24,H-24],fill=(10,12,16),outline=(60,66,84),width=2)
            d.text((px+16,108),"TIMELINE.md",font=F(18,True),fill=ACC)
            vis=[l for l in lines if l[0]<=clock]
            maxl=(H-24-140)//24
            for k,(t,col,txt) in enumerate(vis[-maxl:]):
                d.text((px+16,140+k*24),txt,font=mono,fill=col)
            if first is None: first=im.copy()
            buf=__import__("io").BytesIO(); im.save(buf,"JPEG",quality=92); proc.stdin.write(buf.getvalue())
          proc.stdin.close()
          proc.wait()
        except BaseException:
          if proc.stdin and not proc.stdin.closed:
              proc.stdin.close()
          proc.kill()
          proc.wait()
          raise
        first.save(dest_prefix+"-poster.png")
        # mp4 fallback
        subprocess.run([ffmpeg,"-y","-v","error","-i",dest_prefix+".webm","-c:v","libx264","-crf","24","-pix_fmt","yuv420p","-movflags","+faststart",dest_prefix+".mp4"],check=True)
        print("walkthrough frames",n)

def main(argv):
    if not argv:
        raise SystemExit("usage: make_visuals.py sbs OUTDIR STAMPS DEST TITLE | walkthrough OUTDIR VIDEO START LENGTH SPEED DEST_PREFIX")
    cmd=argv[0]
    if cmd=="sbs": sidebyside(argv[1],[float(x) for x in argv[2].split(",")],argv[3],argv[4])
    elif cmd=="walkthrough": walkthrough(argv[1],argv[2],float(argv[3]),float(argv[4]),float(argv[5]),argv[6])
    else: raise SystemExit(f"unknown command: {cmd}")

if __name__=="__main__":
    main(sys.argv[1:])
