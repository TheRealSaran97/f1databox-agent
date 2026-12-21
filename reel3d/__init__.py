"""3D Reels: script -> neural voiceover -> Blender shots -> text, subtitles and sound -> 9:16 MP4.

    reel3d.render(cfg, snap, post, out_path, audio=music_track)

Writes out_path (.mp4) and the cover (<name>-cover.jpg). Raises on any failure so the caller can
fall back to the 2D animated Reel."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import design
from design import anton, mont

from . import script as scriptmod
from . import voice

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
VO_OFF = 0.15
WHITE = (255, 255, 255)
BG = (4, 8, 14)


def _ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _rgb(c, default=(0, 217, 255)):
    if not c:
        return default
    return tuple(int(v) for v in c[:3])


# ---------------------------------------------------------------------------- drawing helpers
def _fit(d, s, size, max_w, font=anton, minimum=40):
    while size > minimum and d.textlength(s, font=font(size)) > max_w:
        size -= 4
    return font(size)


def _wrap(d, s, f, max_w):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _pill(d, cx, y, s, f, bg, fg, a=255, pad=(28, 14)):
    b = d.textbbox((0, 0), s, font=f)
    tw, th = b[2] - b[0], b[3] - b[1]
    x0 = cx - tw // 2 - pad[0]
    d.rounded_rectangle((x0, y, x0 + tw + 2 * pad[0], y + th + 2 * pad[1]), radius=14, fill=bg + (a,))
    d.text((x0 + pad[0] - b[0], y + pad[1] - b[1]), s, font=f, fill=fg + (a,))
    return y + th + 2 * pad[1]


def _over(base, ov):
    o = np.asarray(ov)
    a = o[:, :, 3:4].astype(np.uint16)
    return ((base.astype(np.uint16) * (255 - a) + o[:, :, :3].astype(np.uint16) * a) // 255).astype(np.uint8)


_SHADE = None


def _shade(img):
    global _SHADE
    if _SHADE is None:
        ys = np.arange(H, dtype=np.float32)
        g = 0.35 + 0.65 * np.clip((ys - 120) / 640, 0, 1)
        g *= 1 - 0.55 * np.clip((ys - 1450) / (H - 1450), 0, 1)
        _SHADE = g[:, None, None]
    return (img.astype(np.float32) * _SHADE).astype(np.uint8)


class Frames:
    def __init__(self, folder):
        self.files = sorted(Path(folder).glob("*.jpg"))
        self.cache = {}

    def get(self, i):
        i = min(max(i, 0), len(self.files) - 1)
        if i not in self.cache:
            self.cache = {i: np.asarray(Image.open(self.files[i]).convert("RGB").resize((W, H), Image.BICUBIC))}
        return self.cache[i]


def _kenburns(img, p, z0=1.0, z1=1.08):
    z = z0 + (z1 - z0) * p
    w, h = int(W / z), int(H / z)
    x0, y0 = (W - w) // 2, (H - h) // 2
    return np.asarray(Image.fromarray(img).crop((x0, y0, x0 + w, y0 + h)).resize((W, H), Image.BILINEAR))



# ---------------------------------------------------------------------------- 3D subject per post
NEWS_TOPICS = [  # first match wins; checked against the story headline
    ("wing", ("wing", "aero", "flap", "drs", "floor", "upgrade", "downforce", "sidepod", "diffuser", "chassis")),
    ("fia", ("penalty", "appeal", "stewards", "fia", "review", "protest", "investigation", "fine", "disqualif",
             "reprimand", "regulation", "rule")),
    ("lights", ("start", "grid", "calendar", "race weekend", "sprint", "testing")),
    ("trophy", ("title", "champion", "trophy", "crown", "award")),
    ("helmet", ("contract", "seat", "sign", "extension", "move", "join", "leave", "future", "replace", "team-mate",
                "teammate", "driver", "rookie", "debut", "retire")),
]


def _hex(cfg, team_id, default=(0, 217, 255)):
    h = (cfg.get("team_colours") or {}).get(team_id or "", "")
    try:
        return list(design.rgb(h)) if h else list(default)
    except Exception:  # noqa: BLE001
        return list(default)


def choose_subject(cfg, snap, post, beats):
    """Which 3D subject films this post: {"type": podium|lights|helmet|trophy|text|wing, "colours", "text"}."""
    import re
    if post.get("scene"):  # set by hand (queued scripts: meta "scene", "scene_text", "scene_colours")
        return {"type": post["scene"], "text": post.get("scene_text"), "colours": post.get("scene_colours")}
    pt = post["post_type"]
    cols = [list(_rgb(b["colour"])) for b in beats if b.get("colour")]
    hero_val = next((str(b.get("value")) for b in beats if b["kind"] == "stat" and b.get("value")), "")
    if pt in ("race_result", "result_update", "sprint_result"):
        return {"type": "podium", "colours": cols[:3]}
    if pt in ("race_preview", "qualifying_result"):
        return {"type": "lights"}
    if pt == "season_countdown":
        m = re.search(r"\d+", post.get("headline", "") + " " + hero_val)
        return {"type": "text", "text": m.group(0) if m else "2027"} if m else {"type": "lights"}
    if pt in ("driver_standings", "constructor_standings", "career_leaderboard"):
        return {"type": "trophy", "colours": cols[:1]}
    if pt == "head_to_head":
        return {"type": "helmet", "colours": cols[:2] if len(cols) >= 2 else None}
    if pt == "driver_report":
        return {"type": "helmet", "colours": [_hex(cfg, post.get("_team_id"))]}
    if pt == "team_report":
        m = re.search(r"P(\d+)", post.get("headline", ""))
        return {"type": "text", "text": f"P{m.group(1)}" if m else "2026", "colours": [_hex(cfg, post.get("_team_id"))]}
    if pt == "on_this_day":
        m = re.search(r"(19|20)\d\d", " ".join(str(b.get(k, "")) for b in beats for k in ("title", "value", "sub")))
        return {"type": "text", "text": m.group(0) if m else "OTD"}
    if pt == "stat_spotlight":
        v = re.sub(r"[^0-9A-Za-z.%+]", "", hero_val)[:6]
        return {"type": "text", "text": v} if v else {"type": "trophy"}
    if pt == "news" and post.get("_story"):
        st = post["_story"]
        title = st.get("title", "").lower()
        col = [_hex(cfg, st.get("team_id"))]
        for kind, words in NEWS_TOPICS:
            if any(w in title for w in words):
                if kind == "fia":
                    return {"type": "text", "text": "FIA", "colours": col}
                return {"type": kind, "colours": col}
        if st.get("kind") == "team":
            return {"type": "text", "text": st.get("name", "F1").split()[0].upper()[:8], "colours": col}
        return {"type": "helmet", "colours": col}
    return {"type": "trophy", "colours": cols[:1]}


# ---------------------------------------------------------------------------- render
def render(cfg, snap, post, out_path, audio=None, track_name=None, script=None):
    """script: optional hand-written {"lines": [...], "beats": [...]} used instead of the auto script."""
    t_start = time.time()
    rc = cfg.get("reel_3d") or {}
    out_path = Path(out_path)
    work = Path(tempfile.mkdtemp(prefix="reel3d-"))
    sc = script or post.get("_script") or scriptmod.build(cfg, snap, post)
    beats = sc["beats"]
    (work / "script.json").write_text(json.dumps(sc, indent=2, default=str))
    print("Reel script:\n  " + "\n  ".join(sc["lines"]))

    # 1. voiceover
    vo = work / "vo.wav"
    timing = voice.synth(sc["lines"], vo, voice=rc.get("voice", "bm_george"), speed=rc.get("voice_speed", 1.2))
    total = timing[-1][1] + VO_OFF + 1.0

    # 2. Blender shots (separate process; a crash can't take the agent down)
    team_col = next((b.get("colour") for b in beats if b.get("colour")), None)
    if post["post_type"] == "news" and post.get("_story", {}).get("team_id"):
        team_col = design.rgb(cfg["team_colours"].get(post["_story"]["team_id"], "#00e0ff"))
    if post.get("accent"):
        team_col = post["accent"]
    accent = [c / 255 for c in _rgb(team_col)] if post.get("accent") or post["post_type"] in ("news", "driver_report", "team_report") and team_col \
        else [0, 0.85, 1]
    stats = [b for b in beats if b["kind"] == "stat"]
    bars = [{"frac": b["frac"], "colour": list(_rgb(b.get("colour")))} for b in stats if b.get("frac") is not None]
    bar_labels = [b.get("bar_label") or b["title"].split()[-1] for b in stats if b.get("frac") is not None]
    if sc.get("bars"):  # a script can give the bars directly: [{"label", "value", "frac", "colour"}]
        bars = [{"frac": x["frac"], "colour": list(_rgb(x.get("colour")))} for x in sc["bars"]]
        bar_labels = [f"{x['label']} {x.get('value', '')}".strip() for x in sc["bars"]]
    subject = choose_subject(cfg, snap, post, beats)
    post["_scene"] = subject.get("type")
    print(f"3D subject: {subject}")
    extra_shots = sc.get("shots") or []  # hand-written scripts: one 3D scene per story
    spec = dict(out=str(work / "shots"), accent=accent, bars=bars if len(bars) >= 2 else [], hero=subject, shots=extra_shots,
                font=str(ROOT / "fonts" / "Anton-Regular.ttf"),
                seed=hash(post["headline"]) % 1000, res_pct=rc.get("resolution_percent", 66),
                samples=rc.get("samples", 10), hero_frames=54, second_frames=45)
    (work / "spec.json").write_text(json.dumps(spec))
    r = subprocess.run([sys.executable, "-m", "reel3d.scene", str(work / "spec.json")], cwd=ROOT,
                       capture_output=True, text=True, timeout=rc.get("render_timeout_min", 35) * 60)
    if "SCENE DONE" not in r.stdout:
        raise RuntimeError("Blender render failed: " + (r.stderr or r.stdout)[-600:])
    print(f"Blender shots rendered in {time.time() - t_start:.0f}s")
    hero, second = Frames(work / "shots" / "hero"), Frames(work / "shots" / "second")
    named = {x["name"]: Frames(work / "shots" / x["name"]) for x in extra_shots}
    layout = json.loads((work / "shots" / "layout.json").read_text())

    # 3. compose
    starts = [VO_OFF + a for a, _ in timing]
    starts[0] = 0.0
    chunks = []
    for (a, b), line in zip(timing, sc["lines"]):
        words, cur, parts = line.split(), [], []
        for w in words:
            cur.append(w)
            if len(" ".join(cur)) >= 16 or w[-1] in ".,?":
                parts.append(" ".join(cur))
                cur = []
        if cur:
            parts.append(" ".join(cur))
        tot, t = sum(len(p) for p in parts), a
        for p in parts:
            dur = (b - a) * len(p) / tot
            chunks.append((t + VO_OFF, t + dur + VO_OFF, p))
            t += dur
    stat_idx = [i for i, b in enumerate(beats) if b["kind"] == "stat"]
    bar_idx = [i for i in stat_idx if not beats[i].get("shot")]
    second_start = starts[bar_idx[0]] if bar_idx else (starts[stat_idx[0]] if stat_idx else None)
    cy = tuple(design.RED)  # theme's brand accent (cyan theme -> electric cyan)

    def frame(t):
        bi = max(i for i, s in enumerate(starts) if s <= t)
        b = beats[bi]
        lt = t - starts[bi]
        if b.get("shot") in named:  # this story's own 3D scene, played from the start of the beat
            img = _shade(named[b["shot"]].get(int(lt * FPS)))
        elif b["kind"] == "hook":
            img = _shade(hero.get(int(t * FPS)))
        elif b["kind"] == "stat" and b.get("shot") == "hold":
            img = _shade(_kenburns(hero.get(10 ** 6), lt / 8.0, 1.0, 1.08))
        elif b["kind"] == "stat":
            img = _shade(second.get(int((t - second_start) * FPS)))
        else:
            img = _shade(_kenburns(hero.get(10 ** 6), lt / max(total - starts[bi], 1), 1.02, 1.12))
        ov = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(ov)
        d.text((64, 170), cfg["handle"].lstrip("@").upper(), font=mont(30, 800), fill=cy + (230,))
        p = _ease(lt / 0.35)
        a, dy = int(255 * p), int(40 * (1 - p))
        if b["kind"] == "hook":
            f = _fit(d, b["title"], 120, W - 140)
            d.text((W // 2, 270 + dy), b["title"], font=f, fill=WHITE + (a,), anchor="ma")
            y = 270 + f.size + 30
            if b.get("quote"):
                fq = mont(44, 800)
                for ln in _wrap(d, f"“{b['quote']}”", fq, W - 160)[:4]:
                    d.text((W // 2, y + dy), ln, font=fq, fill=cy + (a,), anchor="ma")
                    y += 58
            if b.get("sub"):
                d.text((W // 2, y + 14 + dy), b["sub"], font=mont(32, 600), fill=(200, 215, 225, a), anchor="ma")
        elif b["kind"] == "stat":
            col = _rgb(b.get("colour"), cy)
            f = _fit(d, b["title"], 92, W - 140)
            d.text((W // 2, 270 + dy), b["title"], font=f, fill=WHITE + (a,), anchor="ma")
            if b.get("value"):
                fv = _fit(d, str(b["value"]), 230, W - 140)
                vy = 290 + f.size + dy
                d.text((W // 2, vy), str(b["value"]), font=fv, fill=_rgb(b.get("value_colour"), cy) + (a,), anchor="ma")
                ysub = d.textbbox((W // 2, vy), str(b["value"]), font=fv, anchor="ma")[3] + 28 - dy
            else:
                ysub = 300 + f.size
            for k, ln in enumerate(_wrap(d, b.get("sub", ""), mont(36, 700), W - 160)[:2]):
                d.text((W // 2, ysub + k * 48 + dy), ln, font=mont(36, 700), fill=(210, 222, 230, a), anchor="ma")
            if layout.get("bars") and b.get("shot") is None:
                nb = len(layout["bars"])
                cur = -1 if sc.get("bars") else (stat_idx.index(bi) if bi in stat_idx else -1)
                for k, (x, y) in enumerate(layout["bars"]):
                    nm = bar_labels[k] if k < len(bar_labels) else ""
                    hi = k == cur
                    fnt = mont(30 if nb > 3 else 34, 800)
                    d.text((int(x * W), int(y * H) - 30), nm, font=fnt,
                           fill=(cy if hi else (230, 235, 240)) + (255 if hi else 170,), anchor="ms")
        else:
            f = anton(104)
            lines = _wrap(d, b["title"], f, W - 140)[:3]
            y = 270 + dy
            for ln in lines:
                d.text((W // 2, y), ln, font=_fit(d, ln, 104, W - 140), fill=WHITE + (a,), anchor="ma")
                y += 118
            if lt > 1.2:
                pa = int(255 * _ease((lt - 1.2) / 0.3))
                y = _pill(d, W // 2, y + 30, "COMMENT YOUR TAKE", anton(60), (16, 26, 36), WHITE, pa)
                _pill(d, W // 2, y + 18, b["sub"], anton(68), cy, BG, pa)
            if b.get("note"):
                d.text((W // 2, 1480), b["note"], font=mont(30, 600), fill=(200, 215, 225, 220), anchor="ma")
        for a0, b0, c in chunks:  # burnt-in subtitles for muted viewers
            if a0 <= t < b0:
                al = int(255 * _ease((t - a0) / 0.12))
                fs = mont(52, 800)
                tw = d.textlength(c, font=fs)
                d.rounded_rectangle((W // 2 - tw // 2 - 26, 1588, W // 2 + tw // 2 + 26, 1676), radius=18,
                                    fill=(0, 0, 0, int(al * 0.62)))
                d.text((W // 2, 1632), c, font=fs, fill=WHITE + (al,), anchor="mm")
        return _over(img, ov)

    silent = work / "video.mp4"
    n = int(total * FPS)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "19", "-preset", "veryfast",
                          "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    cover_t = min(1.5, starts[1] - 0.1 if len(starts) > 1 else 1.5)
    for i in range(n):
        fr = frame(i / FPS)
        p.stdin.write(fr.tobytes())
        if i == int(cover_t * FPS):
            Image.fromarray(fr).save(str(out_path).replace(".mp4", "-cover.jpg"), "JPEG", quality=92)
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding the 3D Reel")

    # 4. sound: voice + ducked music + whooshes on each cut and on the wing flip
    hits = [0.55] + starts[1:]
    inputs, chains = ["-i", str(silent), "-i", str(vo)], []
    labels = []
    for k, t in enumerate(hits):
        chains.append(f"anoisesrc=d=0.45:c=pink:a=0.6:r=48000,bandpass=f={900 + 300 * (k % 3)}:w=1200,"
                      f"afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.25,volume=0.5,adelay={int(max(t - 0.2, 0) * 1000)}:all=1,"
                      f"aformat=channel_layouts=stereo[w{k}]")
        labels.append(f"[w{k}]")
    music = ""
    if audio and Path(audio).exists():
        inputs += ["-stream_loop", "-1", "-i", str(audio)]
        music = (f"[2:a]atrim=0:{total:.2f},asetpts=N/SR/TB,aformat=sample_rates=48000:channel_layouts=stereo,"
                 f"volume=0.5,afade=t=out:st={total - 1.6:.2f}:d=1.6[m];[m][vk]sidechaincompress=threshold=0.03:"
                 "ratio=6:attack=20:release=350[md];")
    graph = (f"[1:a]adelay={int(VO_OFF * 1000)}:all=1,aformat=sample_rates=48000:channel_layouts=stereo,"
             f"apad=whole_dur={total:.2f},asplit=2[v][vk];" + music + ";".join(chains) + ";"
             + ("[md]" if music else "") + "[v]" + "".join(labels)
             + f"amix=inputs={len(labels) + 1 + (1 if music else 0)}:normalize=0,alimiter=limit=0.95,"
             f"loudnorm=I=-14:TP=-1.5[out]")
    if not music:
        graph = graph.replace("asplit=2[v][vk]", "anull[v]")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[out]",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",  # Instagram rejects >48 kHz "-t", f"{total:.2f}", "-movflags", "+faststart",
                        str(out_path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("Audio mix failed: " + r.stderr[-400:])
    Path(str(out_path).replace(".mp4", "-script.json")).write_text((work / "script.json").read_text())
    print(f"3D Reel done in {time.time() - t_start:.0f}s: {out_path}")
    return out_path
