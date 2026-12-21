"""หน้าเลือกรูปสำหรับแกลเลอรี "งานภาพ" (ใช้บนเครื่องตัวเองเท่านั้น)

วิธีใช้: ดับเบิลคลิก tools/art-picker.bat
หรือรัน  py -3 tools/art-picker.py  แล้วเปิด http://127.0.0.1:8767

ติ๊กรูปที่อยากใส่ในเว็บ เขียนหมายเหตุได้ถ้าต้องการ แล้วกด "บันทึก"
รายชื่อรูปจะถูกเก็บที่ tools/art-picks.json แล้วบอก Claude ว่า "บันทึกแล้ว"

หน้านี้แค่อ่านโฟลเดอร์รูป ไม่แก้ ไม่ย้าย ไม่ลบไฟล์ในนั้น
ภาพย่อเก็บไว้ที่ tools/.picker-cache/ (ลบทิ้งได้ทุกเมื่อ)
ต้องมี Pillow:  py -3 -m pip install pillow
(ถ้าจะดูวิดีโอด้วย ต้องมี opencv-python:  py -3 -m pip install opencv-python)
"""
import hashlib
import io
import json
import mimetypes
import os
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageSequence

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
ART_ROOT = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "D:/รูปภาพ/วาดรูป")
SITE_ART = REPO / "Image"
PICKS = TOOLS / "art-picks.json"
CACHE = TOOLS / ".picker-cache"
PORT = 8767
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v"}
EXTS = IMAGE_EXTS | VIDEO_EXTS
SITE_VIDEO = REPO / "Video" / "Video"
THUMB = 260
MATCH_BITS = 5  # dHash ต่างกันไม่เกินกี่บิตถึงนับว่าเป็นรูปเดียวกับที่อยู่ในเว็บ


def scan():
    items = []
    for dirpath, dirnames, filenames in os.walk(ART_ROOT):
        dirnames.sort()
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix.lower() in EXTS:
                st = p.stat()
                rel = p.relative_to(ART_ROOT).as_posix()
                items.append({"path": rel, "folder": Path(rel).parent.as_posix() if "/" in rel else "",
                              "file": name, "size": st.st_size, "mtime": int(st.st_mtime),
                              "kind": "video" if p.suffix.lower() in VIDEO_EXTS else "image"})
    return items


def video_frame(path):
    """คืนภาพเฟรมที่ 20% ของวิดีโอ พร้อมข้อมูลความยาว (ต้องมี opencv-python)"""
    import cv2  # noqa: PLC0415 - โหลดเฉพาะตอนเจอวิดีโอ
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError("เปิดวิดีโอไม่ได้")
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        codec = int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").decode("ascii", "replace").strip("\x00 ")
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frames * 0.2))
        ok, frame = cap.read()
        if not ok:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok:
            raise ValueError("อ่านเฟรมวิดีโอไม่ได้")
        im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return im, {"duration": round(frames / fps, 1) if fps else 0, "codec": codec}
    finally:
        cap.release()


def first_frame(path):
    if Path(path).suffix.lower() in VIDEO_EXTS:
        return video_frame(path)[0]
    im = Image.open(path)
    if getattr(im, "is_animated", False):
        im = next(ImageSequence.Iterator(im))
    im.load()
    return im


def flatten(im):
    rgba = im.convert("RGBA")
    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    bg.alpha_composite(rgba)
    return bg.convert("RGB")


def dhash(rgb):
    g = rgb.convert("L").resize((9, 8), Image.LANCZOS)
    px = g.tobytes()
    return sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])


class Library:
    def __init__(self):
        self.items = scan()
        self.by_path = {it["path"]: it for it in self.items}
        self.site_hashes = {}
        for f in sorted(SITE_ART.glob("*")) + sorted(SITE_VIDEO.glob("*")):
            if f.suffix.lower() in EXTS:
                try:
                    self.site_hashes[f.name] = dhash(flatten(first_frame(f)))
                except Exception as e:  # noqa: BLE001 - ข้ามไฟล์ที่เปิดไม่ได้
                    print("อ่านรูปในเว็บไม่ได้:", f.name, e)
        CACHE.mkdir(exist_ok=True)
        self.index_file = CACHE / "index.json"
        try:
            self.index = json.loads(self.index_file.read_text("utf-8"))
        except (OSError, ValueError):
            self.index = {}
        self.lock = threading.Lock()
        self.done = 0

    def key(self, it):
        return hashlib.sha1(f'{it["path"]}|{it["size"]}|{it["mtime"]}'.encode()).hexdigest()

    def prepare(self, it):
        """สร้างภาพย่อและ hash (ถ้ายังไม่มี) คืนค่า (ไฟล์ภาพย่อ, ข้อมูล)"""
        k = self.key(it)
        thumb = CACHE / f"{k}.webp"
        info = self.index.get(k)
        if info is None or not thumb.exists():
            src = ART_ROOT / it["path"]
            extra = {}
            if it["kind"] == "video":
                im, extra = video_frame(src)
            else:
                im = first_frame(src)
            rgb = flatten(im)
            info = {"w": rgb.width, "h": rgb.height, "hash": dhash(rgb), **extra}
            rgb.thumbnail((THUMB, THUMB), Image.LANCZOS)
            tmp = thumb.with_suffix(".tmp")
            rgb.save(tmp, "WEBP", quality=80)
            os.replace(tmp, thumb)
            with self.lock:
                self.index[k] = info
        return thumb, info

    def in_site(self, info):
        for name, h in self.site_hashes.items():
            if bin(h ^ info["hash"]).count("1") <= MATCH_BITS:
                return name
        return None

    def warm(self):
        last_save = time.time()
        for it in self.items:
            try:
                _, info = self.prepare(it)
                it.update({k: v for k, v in info.items() if k != "hash"})
                it["inSite"] = self.in_site(info)
            except Exception as e:  # noqa: BLE001
                it["error"] = str(e)
            self.done += 1
            if time.time() - last_save > 5:
                self.flush()
                last_save = time.time()
        self.flush()
        print("เตรียมภาพย่อครบแล้ว", self.done, "รูป")

    def flush(self):
        with self.lock:
            data = json.dumps(self.index)
        tmp = self.index_file.with_suffix(".tmp")
        tmp.write_text(data, "utf-8")
        os.replace(tmp, self.index_file)


LIB = None


def load_picks():
    try:
        return json.loads(PICKS.read_text("utf-8"))
    except (OSError, ValueError):
        return {"picks": [], "note": ""}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8", cache=False):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, f):
        """ส่งไฟล์แบบสตรีม รองรับ Range เพื่อให้วิดีโอใหญ่เล่น/เลื่อนได้"""
        size = f.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            if a:
                start, end = int(a), min(int(b) if b else size - 1, size - 1)
            elif b:
                start = max(size - int(b), 0)
        length = end - start + 1
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                while length > 0:
                    chunk = fh.read(min(1 << 20, length))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    length -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass  # ผู้ใช้ปิดหรือเลื่อนวิดีโอ

    def item_from_query(self):
        q = parse_qs(urlparse(self.path).query)
        return LIB.by_path.get((q.get("p") or [""])[0])  # รับเฉพาะไฟล์ที่สแกนเจอ

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self.send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/api/list":
            return self.send(200, {"root": str(ART_ROOT), "items": LIB.items, "picks": load_picks(),
                                   "done": LIB.done, "total": len(LIB.items)})
        if path == "/api/progress":
            ready = {it["path"]: it.get("inSite") for it in LIB.items if "inSite" in it}
            return self.send(200, {"done": LIB.done, "total": len(LIB.items), "inSite": ready})
        if path in ("/thumb", "/img"):
            it = self.item_from_query()
            if not it:
                return self.send(404, {"error": "not found"})
            if path == "/img":
                return self.send_file(ART_ROOT / it["path"])
            try:
                thumb, _ = LIB.prepare(it)
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"error": str(e)})
            return self.send(200, thumb.read_bytes(), "image/webp", cache=True)
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/save":
            return self.send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            picks = []
            for p in body.get("picks", []):
                it = LIB.by_path.get(p.get("path"))
                if it:
                    picks.append({"path": it["path"], "folder": it["folder"], "file": it["file"],
                                  "note": str(p.get("note", "")).strip()})
            data = {"saved_at": time.strftime("%Y-%m-%d %H:%M:%S"), "art_root": str(ART_ROOT),
                    "count": len(picks), "note": str(body.get("note", "")).strip(), "picks": picks}
            PICKS.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
            self.send(200, {"ok": True, "count": len(picks), "file": str(PICKS)})
        except Exception as e:  # noqa: BLE001
            self.send(400, {"error": str(e)})

    def log_message(self, fmt, *args):
        pass


PAGE = r"""<!DOCTYPE html>
<html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>เลือกรูปและวิดีโอลงเว็บ</title>
<style>
:root{color-scheme:dark;--bg:#0f1520;--panel:#151d2a;--card:#1a2233;--line:#2a3447;--gold:#d8b86b;--text:#e8ecf3;--muted:#9aa5b8;--green:#7fcf95}
*{box-sizing:border-box}html,body{height:100%}body{margin:0;font-family:system-ui,"Segoe UI",Tahoma,sans-serif;background:var(--bg);color:var(--text);display:grid;grid-template-rows:auto 1fr}
header{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;padding:.7rem 1rem;background:#0b1018;border-bottom:1px solid var(--line)}
h1{font-size:1rem;margin:0 .6rem 0 0}
input[type=search],input[type=text],textarea{font:inherit;color:var(--text);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:.35rem .6rem}
input[type=search]{width:14rem}
select{font:inherit;color:var(--text);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:.3rem .5rem}
label.chk{display:flex;gap:.3rem;align-items:center;font-size:.88rem;color:var(--muted)}
button{font:inherit;cursor:pointer;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:.4rem 1rem}
button:hover{border-color:var(--gold)}.primary{background:var(--gold);color:#1a1405;border-color:var(--gold);font-weight:700}
.primary:disabled{opacity:.5;cursor:default}
#status{font-size:.85rem;color:var(--muted)}#status.ok{color:var(--green)}#status.err{color:#e07070}
.spacer{flex:1}
.layout{display:grid;grid-template-columns:17rem 1fr;min-height:0}
aside{overflow:auto;border-right:1px solid var(--line);background:var(--panel);padding:.5rem 0}
aside a{display:flex;justify-content:space-between;gap:.5rem;padding:.3rem .8rem;color:var(--text);text-decoration:none;font-size:.85rem;cursor:pointer}
aside a:hover{background:#1f293b}aside a.on{background:#2a2412;color:var(--gold)}
aside .n{color:var(--muted);white-space:nowrap}aside .sel{color:var(--gold);font-weight:700}
main{overflow:auto;padding:1rem}
.note{display:flex;gap:.6rem;align-items:flex-start;margin-bottom:1rem}.note textarea{flex:1;min-height:2.4rem}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:.7rem}
.card{position:relative;background:var(--card);border:2px solid var(--line);border-radius:12px;overflow:hidden}
.card.on{border-color:var(--gold);box-shadow:0 0 0 3px rgba(216,184,107,.2)}
.pic{display:block;width:100%;aspect-ratio:1;background:#2a3140;border:0;padding:0;cursor:pointer}
.pic img{width:100%;height:100%;object-fit:contain;display:block}
.tick{position:absolute;top:.45rem;left:.45rem;width:1.6rem;height:1.6rem;border-radius:50%;border:2px solid #fff;background:#0008;display:grid;place-items:center;font-weight:900;color:#1a1405;pointer-events:none}
.card.on .tick{background:var(--gold);border-color:var(--gold)}.card.on .tick::after{content:"✓"}
.zoom{position:absolute;top:.4rem;right:.4rem;padding:.15rem .5rem;font-size:.8rem;background:#000a}
.meta{padding:.45rem .55rem;font-size:.78rem}
.meta .f{word-break:break-all}.meta .d{color:var(--muted);margin-top:.15rem}
.site{display:inline-block;margin-top:.25rem;padding:.05rem .45rem;border-radius:999px;background:#1f3a2a;color:var(--green);font-size:.72rem}
.vid{position:absolute;left:.45rem;top:calc(min(100%,170px) - 2rem);padding:.1rem .45rem;border-radius:6px;background:#000c;font-size:.75rem}
.big{display:inline-block;margin-top:.25rem;margin-left:.25rem;padding:.05rem .45rem;border-radius:999px;background:#3a2a1f;color:#f0b37a;font-size:.72rem}
.pic{position:relative}.pic .play{position:absolute;inset:0;display:grid;place-items:center;font-size:2rem;color:#fffc;text-shadow:0 2px 8px #000;pointer-events:none}
.meta input{width:100%;margin-top:.35rem;font-size:.8rem}
.empty{color:var(--muted);padding:2rem;text-align:center}
dialog{max-width:92vw;max-height:92vh;padding:0;border:1px solid var(--line);border-radius:12px;background:#111}
dialog img,dialog video{display:block;max-width:90vw;max-height:84vh;object-fit:contain}
dialog p{margin:0;padding:.5rem .8rem;font-size:.85rem;color:var(--muted)}
dialog::backdrop{background:#000c}
@media(max-width:760px){.layout{grid-template-columns:1fr}aside{max-height:30vh;border-right:0;border-bottom:1px solid var(--line)}}
</style></head><body>
<header>
<h1>เลือกรูปและวิดีโอลงเว็บ</h1>
<input id="q" type="search" placeholder="ค้นหาชื่อไฟล์/โฟลเดอร์">
<select id="kind"><option value="">รูป + วิดีโอ</option><option value="image">รูปเท่านั้น</option><option value="video">วิดีโอเท่านั้น</option></select>
<label class="chk"><input id="onlySel" type="checkbox">เฉพาะที่ติ๊ก</label>
<label class="chk"><input id="hideSite" type="checkbox">ซ่อนรูปที่อยู่ในเว็บแล้ว</label>
<span class="spacer"></span>
<span id="status">กำลังโหลด…</span>
<button id="clear" type="button">ล้างที่ติ๊ก</button>
<button id="save" class="primary" type="button">บันทึก (0)</button>
</header>
<div class="layout">
<aside id="folders"></aside>
<main>
<div class="note"><textarea id="gnote" placeholder="หมายเหตุถึง Claude (ถ้ามี) เช่น อยากให้รูปไหนอยู่แถวแรก"></textarea></div>
<div id="grid" class="grid"></div>
</main>
</div>
<dialog id="dlg"><img id="dlgImg" alt=""><video id="dlgVid" controls playsinline hidden></video><p id="dlgCap"></p></dialog>
<script>
let items=[],picks=new Map(),folder=null,dirty=false;
const $=s=>document.querySelector(s),grid=$("#grid");
const enc=p=>encodeURIComponent(p);
function el(t,p={},...k){const e=Object.assign(document.createElement(t),p);e.append(...k);return e}
function setStatus(t,c=""){const s=$("#status");s.textContent=t;s.className=c}
function markDirty(){dirty=true;updateCount();setStatus("ยังไม่ได้บันทึก")}
function updateCount(){$("#save").textContent=`บันทึก (${picks.size})`;renderFolders()}
function dur(s){s=Math.round(s||0);return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
function kb(n){return n>1048576?(n/1048576).toFixed(1)+" MB":Math.round(n/1024)+" KB"}
function visible(){
  const kind=$("#kind").value,q=$("#q").value.trim().toLowerCase(),onlySel=$("#onlySel").checked,hideSite=$("#hideSite").checked;
  return items.filter(it=>(folder===null||it.folder===folder||it.folder.startsWith(folder+"/"))
    &&(!kind||it.kind===kind)&&(!q||it.path.toLowerCase().includes(q))&&(!onlySel||picks.has(it.path))&&(!hideSite||!it.inSite));
}
function renderFolders(){
  const counts=new Map(),sel=new Map();
  for(const it of items){
    const parts=it.folder?it.folder.split("/"):[];
    for(let i=0;i<=parts.length;i++){const f=parts.slice(0,i).join("/");counts.set(f,(counts.get(f)||0)+1);if(picks.has(it.path))sel.set(f,(sel.get(f)||0)+1)}
  }
  const box=$("#folders");box.textContent="";
  const add=(f,label,depth)=>{
    const a=el("a",{className:folder===f?"on":"",title:f||"ทั้งหมด"});
    a.style.paddingLeft=(0.8+depth*0.8)+"rem";
    a.append(el("span",{textContent:label}),el("span",{className:"n"},...(sel.get(f)?[el("span",{className:"sel",textContent:"✓"+sel.get(f)+" "})]:[]),String(counts.get(f)||0)));
    a.onclick=()=>{folder=f;renderFolders();renderGrid();$("main").scrollTop=0};
    box.append(a);
  };
  add(null,"ทั้งหมด",0);counts.set(null,items.length);
  [...counts.keys()].filter(f=>f).sort((a,b)=>a.localeCompare(b,"th")).forEach(f=>add(f,"📁 "+f.split("/").pop(),f.split("/").length-1));
  const all=box.firstChild;all.lastChild.textContent=items.length;if(picks.size)all.lastChild.prepend(el("span",{className:"sel",textContent:"✓"+picks.size+" "}));
}
function card(it){
  const on=picks.has(it.path);
  const c=el("div",{className:"card"+(on?" on":"")});c.dataset.path=it.path;
  const pic=el("button",{className:"pic",type:"button",title:"กดเพื่อติ๊ก/เอาออก"},el("img",{src:"/thumb?p="+enc(it.path),loading:"lazy",alt:it.file}));
  if(it.kind==="video")pic.append(el("span",{className:"play",textContent:"▶"}));
  pic.onclick=()=>{if(picks.has(it.path))picks.delete(it.path);else picks.set(it.path,"");markDirty();c.replaceWith(card(it))};
  const zoom=el("button",{className:"zoom",type:"button",textContent:"🔍"});
  zoom.onclick=()=>{const v=it.kind==="video",img=$("#dlgImg"),vid=$("#dlgVid");
    img.hidden=v;vid.hidden=!v;if(v){vid.src="/img?p="+enc(it.path);vid.play().catch(()=>{})}else img.src="/img?p="+enc(it.path);
    $("#dlgCap").textContent=it.path;$("#dlg").showModal()};
  const meta=el("div",{className:"meta"},el("div",{className:"f",textContent:it.file}),
    el("div",{className:"d",textContent:(it.kind==="video"?"🎬 "+(it.duration!=null?dur(it.duration)+" · ":""):"")+(it.folder||"(โฟลเดอร์หลัก)")+" · "+(it.w?it.w+"×"+it.h+" · ":"")+kb(it.size)}));
  if(it.kind==="video"&&it.size>50*1048576)meta.append(el("span",{className:"big",textContent:"ไฟล์ใหญ่ ต้องตัด/ย่อก่อน",title:"GitHub รับไฟล์ไม่เกิน 100 MB และเว็บจะโหลดช้า"}));
  if(it.inSite)meta.append(el("span",{className:"site",textContent:"อยู่ในเว็บแล้ว",title:it.inSite}));
  if(on){const n=el("input",{type:"text",value:picks.get(it.path),placeholder:"หมายเหตุ (ถ้ามี)"});n.oninput=()=>{picks.set(it.path,n.value);dirty=true;setStatus("ยังไม่ได้บันทึก")};meta.append(n)}
  c.append(pic,el("span",{className:"tick"}),zoom,meta);
  return c;
}
function renderGrid(){
  const v=visible();grid.textContent="";
  if(!v.length){grid.append(el("p",{className:"empty",textContent:"ไม่มีรูปตรงเงื่อนไข"}));return}
  grid.append(...v.map(card));
}
async function poll(){
  const r=await fetch("/api/progress"),j=await r.json();
  for(const it of items){
    if(!(it.path in j.inSite)||it.inSite===j.inSite[it.path])continue;
    it.inSite=j.inSite[it.path];
    const old=grid.querySelector(`[data-path="${CSS.escape(it.path)}"]`);
    if(old&&!old.contains(document.activeElement))old.replaceWith(card(it));
  }
  if(j.done<j.total){if(!dirty)setStatus(`กำลังเตรียมภาพย่อ ${j.done}/${j.total}`);setTimeout(poll,2500)}
  else{if(!dirty)setStatus("พร้อมแล้ว · "+items.length+" รูป");if($("#hideSite").checked)renderGrid()}
}
async function load(){
  const r=await fetch("/api/list"),j=await r.json();
  items=j.items;picks=new Map(j.picks.picks.map(p=>[p.path,p.note||""]).filter(([p])=>items.some(it=>it.path===p)));
  $("#gnote").value=j.picks.note||"";
  renderFolders();renderGrid();updateCount();poll();
}
$("#q").addEventListener("input",renderGrid);
$("#onlySel").onchange=renderGrid;$("#hideSite").onchange=renderGrid;
$("#gnote").oninput=()=>{dirty=true;setStatus("ยังไม่ได้บันทึก")};
$("#dlg").onclick=e=>{if(e.target.id!=="dlgVid")$("#dlg").close()};
$("#dlg").onclose=()=>{const v=$("#dlgVid");v.pause();v.removeAttribute("src");v.load()};
$("#kind").onchange=renderGrid;
$("#clear").onclick=()=>{if(picks.size&&confirm(`เอาที่ติ๊กไว้ ${picks.size} รูปออกทั้งหมด?`)){picks.clear();markDirty();renderGrid()}};
$("#save").onclick=async()=>{
  setStatus("กำลังบันทึก…");
  const order=new Map(items.map((it,i)=>[it.path,i]));
  const body={note:$("#gnote").value,picks:[...picks].sort((a,b)=>order.get(a[0])-order.get(b[0])).map(([path,note])=>({path,note}))};
  try{const r=await fetch("/api/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}),j=await r.json();
    if(!r.ok)throw new Error(j.error);dirty=false;setStatus(`บันทึกแล้ว ✓ ${j.count} รูป · บอก Claude ได้เลยว่า "บันทึกแล้ว"`,"ok");
  }catch(e){setStatus("บันทึกไม่สำเร็จ: "+e.message,"err")}
};
addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
load();
</script></body></html>"""


if __name__ == "__main__":
    # Thai text must not crash consoles that use a non-UTF-8 code page (e.g. cp932).
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if not ART_ROOT.is_dir():
        sys.exit(f"ไม่พบโฟลเดอร์รูป: {ART_ROOT}")
    print("กำลังสแกน", ART_ROOT)
    LIB = Library()
    print("พบรูป", len(LIB.items), "ไฟล์ · รูปในเว็บ", len(LIB.site_hashes), "ไฟล์")
    threading.Thread(target=LIB.warm, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print("หน้าเลือกรูปเปิดที่", url, "(กด Ctrl+C หรือปิดหน้าต่างนี้เพื่อปิด)")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
