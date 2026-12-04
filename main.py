"""Free end-to-end Reel bot: idea -> script -> voice -> footage -> video -> Instagram.
Usage:  python main.py render   |   python main.py post   |   python main.py all
"""
import asyncio, json, os, sys, time, textwrap, random, pathlib
import requests, yaml, edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import (VideoFileClip, AudioFileClip, ImageClip,
                            CompositeVideoClip, concatenate_videoclips, concatenate_audioclips)
from moviepy.video.fx.all import loop

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"; TMP = ROOT / "tmp"
OUT.mkdir(exist_ok=True); TMP.mkdir(exist_ok=True)
CFG = yaml.safe_load(open(ROOT / "config.yaml"))
HISTORY = ROOT / "history.json"
W, H = 1080, 1920


def history():
    return json.load(open(HISTORY)) if HISTORY.exists() else []


# ---------- 1. idea + script (Gemini free tier) ----------
def make_script():
    used = [h["title"] for h in history()][-30:]
    prompt = f"""You write viral short-form video scripts.
Niche: {CFG['niche']}. Audience: {CFG['audience']}. Tone: {CFG['tone']}. Language: {CFG['language']}.
Already used ideas (do NOT repeat): {used}
Return ONLY JSON with keys:
 "title": short idea title,
 "caption": Instagram caption (max 2 sentences, hook first),
 "hashtags": list of {CFG['hashtags_count']} hashtags without the # sign,
 "scenes": list of exactly {CFG['scenes']} objects with
    "line": one spoken sentence (max 15 words; first one is a strong hook),
    "search": 1-2 word English stock-footage search term matching the line."""
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{CFG['gemini_model']}:generateContent?key={os.environ['GEMINI_API_KEY']}")
    r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json"}}, timeout=60)
    r.raise_for_status()
    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])


# ---------- 2. voice (edge-tts, free, no key) ----------
def make_voice(text, path):
    asyncio.run(edge_tts.Communicate(text, CFG["voice"]).save(str(path)))


# ---------- 3. footage (Pexels free API) ----------
def get_footage(query, path):
    r = requests.get("https://api.pexels.com/videos/search",
                     headers={"Authorization": os.environ["PEXELS_API_KEY"]},
                     params={"query": query, "orientation": "portrait", "per_page": 8}, timeout=30)
    r.raise_for_status()
    vids = r.json().get("videos", [])
    if not vids:
        raise RuntimeError(f"No footage for '{query}'")
    files = random.choice(vids)["video_files"]
    files = [f for f in files if f.get("width") and f["width"] <= 1080] or files
    best = max(files, key=lambda f: f["height"])
    with requests.get(best["link"], stream=True, timeout=120) as d:
        d.raise_for_status()
        with open(path, "wb") as fh:
            for chunk in d.iter_content(1 << 20):
                fh.write(chunk)


# ---------- 4. captions burned in (Pillow, no ImageMagick) ----------
def caption_png(text, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 72)
    except OSError:
        font = ImageFont.load_default()
    lines = textwrap.wrap(text, 22)
    y = int(H * 0.62)
    for ln in lines:
        w = d.textlength(ln, font=font)
        x = (W - w) / 2
        d.text((x, y), ln, font=font, fill="white", stroke_width=6, stroke_fill="black")
        y += 90
    img.save(path)


# ---------- 5. assemble ----------
def scene_clip(video_path, audio_path, text, i):
    audio = AudioFileClip(str(audio_path))
    dur = audio.duration + 0.35
    v = VideoFileClip(str(video_path)).without_audio()
    v = v.resize(max(W / v.w, H / v.h))
    v = v.crop(x_center=v.w / 2, y_center=v.h / 2, width=W, height=H)
    v = loop(v, duration=dur) if v.duration < dur else v.subclip(0, dur)
    png = TMP / f"cap{i}.png"; caption_png(text, png)
    cap = ImageClip(str(png)).set_duration(dur)
    return CompositeVideoClip([v, cap]).set_audio(audio), audio


def render():
    data = make_script()
    print("Idea:", data["title"])
    clips, audios = [], []
    for i, s in enumerate(data["scenes"]):
        ap, vp = TMP / f"a{i}.mp3", TMP / f"v{i}.mp4"
        make_voice(s["line"], ap)
        get_footage(s["search"], vp)
        c, a = scene_clip(vp, ap, s["line"], i)
        clips.append(c); audios.append(a)
    final = concatenate_videoclips(clips, method="compose")
    name = time.strftime("%Y%m%d-%H%M%S")
    path = OUT / f"{name}.mp4"
    final.write_videofile(str(path), fps=30, codec="libx264", audio_codec="aac",
                          preset="medium", threads=2, logger=None)
    tags = " ".join("#" + t.lstrip("#") for t in data["hashtags"])
    meta = {"title": data["title"], "file": path.name, "caption": f"{data['caption']}\n\n{tags}", "posted": False}
    h = history(); h.append(meta); json.dump(h, open(HISTORY, "w"), indent=2)
    # keep repo small: keep only the 3 newest videos
    for old in sorted(OUT.glob("*.mp4"))[:-3]:
        old.unlink()
    print("Rendered", path)


# ---------- 6. publish (Instagram Graph API, free) ----------
def post():
    h = history()
    todo = [m for m in h if not m["posted"]]
    if not todo:
        print("Nothing to post"); return
    m = todo[-1]
    repo, branch = os.environ["GITHUB_REPOSITORY"], os.environ.get("GITHUB_REF_NAME", "main")
    video_url = f"https://raw.githubusercontent.com/{repo}/{branch}/out/{m['file']}"
    uid, tok = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    base = f"https://graph.facebook.com/v21.0/{uid}"
    time.sleep(20)  # let the raw file become available
    r = requests.post(f"{base}/media", data={"media_type": "REELS", "video_url": video_url,
                      "caption": m["caption"], "access_token": tok}, timeout=60)
    r.raise_for_status(); cid = r.json()["id"]
    for _ in range(40):  # wait for Instagram to process (up to ~6 min)
        st = requests.get(f"https://graph.facebook.com/v21.0/{cid}",
                          params={"fields": "status_code,status", "access_token": tok}, timeout=30).json()
        print("Status:", st)
        if st.get("status_code") == "FINISHED": break
        if st.get("status_code") == "ERROR": raise RuntimeError(st)
        time.sleep(10)
    p = requests.post(f"{base}/media_publish", data={"creation_id": cid, "access_token": tok}, timeout=60)
    p.raise_for_status()
    m["posted"] = True; json.dump(h, open(HISTORY, "w"), indent=2)
    print("Published:", p.json())


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("render", "all"): render()
    if cmd == "post" or (cmd == "all" and CFG["auto_post"]): post()
