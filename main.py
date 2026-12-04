"""Free end-to-end Reel bot: idea -> script -> voice -> footage -> video -> Instagram.
Usage:  python main.py render   |   python main.py post   |   python main.py all
"""
import asyncio, json, os, sys, time, textwrap, random, pathlib
import requests, yaml, edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import (AudioFileClip, ImageClip,
                            CompositeVideoClip, concatenate_videoclips, concatenate_audioclips)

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
    "image_prompt": a vivid English prompt for an AI image matching the line. Cinematic, moody, dark, mysterious,
       dramatic lighting, vertical composition. No text, no logos, no real or famous people, no faces in close-up."""
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{CFG['gemini_model']}:generateContent?key={os.environ['GEMINI_API_KEY']}")
    r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json"}}, timeout=60)
    r.raise_for_status()
    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])


# ---------- 2. voice (edge-tts, free, no key) ----------
def make_voice(text, path):
    asyncio.run(edge_tts.Communicate(text, CFG["voice"]).save(str(path)))


# ---------- 3. visuals (Pollinations AI images: free, no key) ----------
def get_image(prompt, path, seed):
    from urllib.parse import quote
    full = prompt + ", cinematic, dramatic lighting, ultra detailed, 35mm film look, no text"
    url = (f"https://image.pollinations.ai/prompt/{quote(full)}"
           f"?width=768&height=1344&model=flux&nologo=true&seed={seed}")
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=120, headers={"User-Agent": "reel-bot/1.0"})
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                open(path, "wb").write(r.content)
                return True
            print("image attempt", attempt + 1, "status", r.status_code)
        except requests.RequestException as e:
            print("image attempt", attempt + 1, "error", e)
        time.sleep(20)  # free tier allows ~1 request per 15 seconds
    return False


def cover_image(src, dst):
    """Make a 1080x1920 picture; falls back to a dark gradient if the image failed."""
    if src and pathlib.Path(src).exists():
        im = Image.open(src).convert("RGB")
        scale = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1))
        l, t = (im.width - W) // 2, (im.height - H) // 2
        im.crop((l, t, l + W, t + H)).save(dst)
    else:
        im = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(im)
        for y in range(H):
            c = int(10 + 30 * y / H)
            d.line([(0, y), (W, y)], fill=(c, c, c + 15))
        im.save(dst)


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
def scene_clip(img_path, audio_path, text, i):
    audio = AudioFileClip(str(audio_path))
    dur = audio.duration + 0.35
    base = TMP / f"cover{i}.png"; cover_image(img_path, base)
    pic = (ImageClip(str(base)).set_duration(dur)
           .resize(lambda t: 1 + 0.08 * t / dur).set_position("center"))
    png = TMP / f"cap{i}.png"; caption_png(text, png)
    cap = ImageClip(str(png)).set_duration(dur)
    return CompositeVideoClip([pic, cap], size=(W, H)).set_audio(audio), audio


def render():
    data = make_script()
    print("Idea:", data["title"])
    clips, audios = [], []
    for i, s in enumerate(data["scenes"]):
        ap, ip = TMP / f"a{i}.mp3", TMP / f"img{i}.jpg"
        make_voice(s["line"], ap)
        ok = get_image(s.get("image_prompt") or s["line"], ip, seed=random.randint(1, 99999))
        c, a = scene_clip(ip if ok else None, ap, s["line"], i)
        time.sleep(16)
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
    host = os.environ.get("IG_HOST", "https://graph.facebook.com") + "/v25.0"
    base = f"{host}/{uid}"
    time.sleep(20)  # let the raw file become available
    r = requests.post(f"{base}/media", data={"media_type": "REELS", "video_url": video_url,
                      "caption": m["caption"], "access_token": tok}, timeout=60)
    r.raise_for_status(); cid = r.json()["id"]
    for _ in range(40):  # wait for Instagram to process (up to ~6 min)
        st = requests.get(f"{host}/{cid}",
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
