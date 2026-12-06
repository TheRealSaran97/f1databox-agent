"""Animated 9:16 Reels for f1.databox, designed for phones.

Timeline:  HOOK (headline punches in over moving speed lines)
        -> DATA (header glides up, rows slide in on the beat, bars grow, numbers count up, P1 pulses)
        -> OUTRO (follow / share card pops in)
Everything important stays inside Instagram's safe zone (clear of the top bar, the caption and the
buttons on the right).
"""
import datetime as dt
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter

import design
from design import WHITE, anton, mont

RW, RH = 1080, 1920
FPS = 30
X0, X1 = 64, 1080 - 150          # keep clear of Instagram's right-hand buttons
TOP, BOTTOM = 250, 1500          # keep clear of the top bar and the caption
GOLD = (255, 196, 0)

# BPM and the moment the beat "drops" for each soundtrack, so the animation lands on the music
TRACK_TIMING = {"race": (140, 2.57), "hype": (128, 1.875), "tense": (100, 1.2), "epic": (90, 1.33),
                "chill": (85, 1.41), "v10": (120, 1.3)}


def ease_out(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x):  # slight overshoot: feels punchy
    x = max(0.0, min(1.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def rgb(h):
    return design.rgb(h)


# ----------------------------------------------------------------------------- row specs per post type
def _split(name):
    parts = name.split()
    return (" ".join(parts[:-1]), parts[-1]) if len(parts) > 1 else ("", name)


def _num(v):
    return design._n(v)


def rows_for(cfg, snap, post):
    """Returns {'rows': [...], 'hero': {...}|None}. A row: pos, colour, first, last, sub, value,
    num (count-up target), suffix, frac (bar), section (header line)."""
    team = lambda tid: rgb(cfg["team_colours"].get(tid, "#8a8f99"))
    pt = post["post_type"]
    rows, hero = [], None
    if pt in ("race_result", "sprint_result", "result_update"):
        res = (snap["latest_sprint"] if pt == "sprint_result" else snap["last_race"])["results"][:10]
        for r in res:
            f, l = _split(r["name"])
            d = r["grid"] - r["pos"] if r["grid"] else 0
            sub = r["team"] + (f"  ·  +{d} places" if d > 0 else "") + ("  ·  fastest lap" if r.get("fastest_lap") else "")
            rows.append(dict(pos=str(r["pos"]), colour=team(r["team_id"]), first=f, last=l, sub=sub, value=r["time"]))
    elif pt == "qualifying_result":
        for r in snap["latest_qualifying"]["results"][:10]:
            f, l = _split(r["name"])
            rows.append(dict(pos=str(r["pos"]), colour=team(r["team_id"]), first=f, last=l, sub=r["team"],
                             value=r["time"] if r["pos"] == 1 else r["gap"]))
    elif pt == "driver_standings":
        ds = snap["driver_standings"][:10]
        lead = ds[0]["points"] or 1
        for r in ds:
            f, l = _split(r["name"])
            gap = "Leader" if r["pos"] == 1 else f"-{_num(r['gap_to_leader'])}"
            rows.append(dict(pos=str(r["pos"]), colour=team(r["team_id"]), first=f, last=l, sub=f"{r['team']}  ·  {gap}",
                             value="", num=r["points"], suffix=" pts", frac=r["points"] / lead))
    elif pt == "constructor_standings":
        cs = snap["constructor_standings"][:10]
        lead = cs[0]["points"] or 1
        for r in cs:
            rows.append(dict(pos=str(r["pos"]), colour=team(r["team_id"]), first="", last=r["team"],
                             sub=f"{r['wins']} win{'s' if r['wins'] != 1 else ''}", value="", num=r["points"],
                             suffix=" pts", frac=r["points"] / lead))
    elif pt == "stat_spotlight":
        m = post.get("metric") or "wins"
        rev = m == "avg_finish"
        ds = snap["season_stats"]
        if rev:
            ds = [r for r in ds if r["starts"] >= max(3, snap["round"] // 2)]
        ds = sorted(ds, key=lambda r: (r[m] if rev else -r[m], r["name"]))[:8]
        top = max(abs(r[m]) for r in ds) or 1
        lo = min(r[m] for r in ds) or 1
        f, l = _split(ds[0]["name"])
        hero = dict(num=ds[0][m], label=design.METRIC_LABELS[m], first=f, last=l, sub=ds[0]["team"],
                    colour=team(ds[0]["team_id"]))
        for i, r in enumerate(ds[1:], start=2):
            f, l = _split(r["name"])
            rows.append(dict(pos=str(i), colour=team(r["team_id"]), first=f, last=l, sub=r["team"], value="",
                             num=r[m], suffix="", frac=(lo / r[m]) if rev and r[m] else abs(r[m]) / top))
    elif pt == "head_to_head":
        for r in snap["teammate_quali_h2h"]:
            a, b = r["a_wins"], r["b_wins"]
            rows.append(dict(pos="", colour=team(r["team_id"]), first=r["team"], last=f"{r['a']}  vs  {r['b']}", sub="",
                             value=f"{a}–{b}", frac=a / ((a + b) or 1), split=True))
    elif pt == "race_preview":
        nx = snap["next_race"]
        tz = ZoneInfo(cfg["display_timezone"])
        days = nx["days_to_race"]
        hero = dict(text="RACE DAY" if days == 0 else ("TOMORROW" if days == 1 else f"IN {days} DAYS"),
                    label=f"{nx['circuit']}  ·  {nx['country']}")
        rows.append(dict(section=f"Schedule ({cfg['display_timezone_label']})"))
        for label, iso in list(nx["sessions"].items())[-4:]:
            when = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(tz)
            rows.append(dict(pos="", colour=design.HIGHLIGHT if label == "Race" else design.GREY, first="", last=label,
                             sub="", value=when.strftime("%a %H:%M")))
        hist = nx.get("history")
        if hist and hist["recent_winners"]:
            rows.append(dict(section="Recent winners here"))
            for w in hist["recent_winners"][:3]:
                f, l = _split(w["name"])
                rows.append(dict(pos=w["season"], colour=team(w["team_id"]), first=f, last=l, sub=w["team"], value=""))
    elif pt in ("driver_report", "team_report"):
        col = team(post.get("_team_id") or "")
        hero = dict(text=post["_hero"]["text"], label=post["_hero"]["label"])
        for label, value in post["_tiles"]:
            rows.append(dict(pos="", colour=col, first="", last=label, sub="", value=str(value)))
    elif pt == "career_leaderboard":
        b = post["_board"]["rows"][:8]
        top = max(r["value"] for r in b) or 1
        for i, r in enumerate(b):
            f, l = _split(r["name"])
            rows.append(dict(pos=str(i + 1), colour=team(r["team_id"]), first=f, last=l, sub=r["team"], value="",
                             num=r["value"], suffix="", frac=r["value"] / top))
    elif pt == "season_countdown":
        cd = post["_countdown"]
        hero = dict(num=cd["days"], label="Days to lights out")
        for r in cd["races"]:
            when = dt.date.fromisoformat(r["date"]).strftime("%d %b")
            rows.append(dict(pos=str(r["round"]), colour=design.RED, first="", last=r["race"], sub=r["country"], value=when))
    elif pt == "news":
        st = post["_story"]
        f, l = _split(st["name"])
        hero = dict(text=str(st["career"]["wins"]), label="Career wins")
        col = team(st.get("team_id") or "")
        rows.append(dict(section="Career"))
        for label, value in [t for t in st["career_tiles"] if t[0].lower() not in ("career wins", "seasons")]:
            if True:
                rows.append(dict(pos="", colour=col, first="", last=label.replace("Career ", ""), sub="", value=str(value)))
        rows.append(dict(section=f"{snap['season']} so far"))
        for label, value in st["season_tiles"][:4]:
            rows.append(dict(pos="", colour=col, first="", last=label, sub="", value=str(value)))
    elif pt == "on_this_day":
        ev = post["_otd"]
        hero = dict(text=ev["season"], label=f"{ev['race']}  ·  {ev['circuit']}")
        for i, r in enumerate(ev["podium"]):
            f, l = _split(r["name"])
            rows.append(dict(pos=str(i + 1), colour=team(r["team_id"]), first=f, last=l, sub=r["team"], value="",
                             medal=[GOLD, (192, 197, 206), (205, 127, 50)][i]))
    return {"rows": rows, "hero": hero}


# ----------------------------------------------------------------------------- drawing helpers
def _bg():
    img = Image.new("RGB", (RW, RH), design.BG)
    d = ImageDraw.Draw(img)
    for y in range(RH):  # soft vertical gradient
        k = y / RH
        b = design.BG
        d.line([(0, y), (RW, y)], fill=(int(b[0] + 10 * k), int(b[1] + 8 * k), int(b[2] + 14 * k)))
    return img


def _speed_lines():
    w = RW * 2
    img = Image.new("RGBA", (w, RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    import random
    rnd = random.Random(3)
    for _ in range(70):
        y = rnd.randint(0, RH)
        x = rnd.randint(0, w)
        ln = rnd.randint(120, 520)
        a = rnd.randint(18, 55)
        d.line([(x, y), (x + ln, y - ln * 0.35)], fill=(255, 255, 255, a), width=rnd.choice((2, 3, 4)))
    return img


def _text_w(d, s, f):
    return d.textlength(s, font=f)


def _fit(d, s, font_fn, max_w, start, minimum):
    size = start
    while size > minimum and _text_w(d, s, font_fn(size)) > max_w:
        size -= 2
    return font_fn(size)


def _wrap(d, text, font, max_w):
    return design._wrap(d, text, font, max_w)


def _row_tile(r, w, h):
    """Pre-render one row (without its animated value/bar) as an RGBA tile."""
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    if r.get("section"):
        d.text((4, h - 14), " ".join(r["section"].upper()), font=mont(24, 800), fill=design.GREY, anchor="ls")
        return tile
    d.rounded_rectangle([0, 6, w, h - 6], radius=18, fill=design.PANEL)
    d.rounded_rectangle([0, 6, 12, h - 6], radius=6, fill=r["colour"])
    x = 34
    if r.get("medal"):
        d.ellipse([x, h / 2 - 26, x + 52, h / 2 + 26], fill=r["medal"])
        d.text((x + 26, h / 2), r["pos"], font=anton(32), fill=design.BG, anchor="mm")
        x += 76
    elif r.get("pos"):
        pf = anton(int(h * 0.48) if len(r["pos"]) <= 2 else int(h * 0.34))
        d.text((x, h / 2), r["pos"], font=pf, fill=WHITE, anchor="lm")
        x += max(78, int(_text_w(d, r["pos"], pf)) + 26)
    value_room = 230 if (r.get("value") or r.get("num") is not None) else 0
    name_w = w - x - value_room - 20
    has_sub = bool(r.get("sub"))
    base = int(h * (0.38 if has_sub else 0.42))
    lf = _fit(d, r["last"].upper(), lambda s: mont(s, 800), name_w - (_text_w(d, r["first"] + " ", mont(base, 500)) if r["first"] else 0), base, 22)
    ff = mont(int(lf.size * 0.82), 500)
    y = h / 2 - (10 if has_sub else 0)
    if r["first"]:
        d.text((x, y), r["first"] + " ", font=ff, fill=(200, 204, 214), anchor="ls" if has_sub else "lm")
        x2 = x + _text_w(d, r["first"] + " ", ff)
    else:
        x2 = x
    d.text((x2, y), r["last"].upper(), font=lf, fill=WHITE, anchor="ls" if has_sub else "lm")
    if has_sub:
        d.text((x, y + 10), r["sub"], font=mont(max(20, int(h * 0.25)), 500), fill=(150, 156, 170), anchor="lt")
    return tile


def _value_text(r, p):
    if r.get("num") is not None:
        v = r["num"] * ease_out(p)
        s = _num(round(v, 2)) if not float(r["num"]).is_integer() else str(int(round(v)))
        return s + r.get("suffix", "")
    return r.get("value", "")


# ----------------------------------------------------------------------------- the reel
def render(cfg, snap, post, out_path, audio=None, track_name=None, seconds=10.5):
    spec = rows_for(cfg, snap, post)
    rows, hero = spec["rows"], spec["hero"]
    bpm, drop = TRACK_TIMING.get(track_name or "", (120, 1.4))
    beat = 60 / bpm
    hook_end = max(1.3, min(drop, 2.8))
    stagger = beat / 2 if len(rows) > 6 else beat
    outro_start = seconds - 3.2   # follow banner shows while people are still watching

    bg = _bg()
    lines = _speed_lines()
    probe = ImageDraw.Draw(bg)
    kicker = design._kicker(snap, post["post_type"], post).upper()
    head = post["headline"].upper()
    hook_head = (post.get("cover_headline") or post["headline"]).upper()   # news: the quoted headline
    hook_sub = (post.get("cover_subline") or post["subline"]).replace("swipe for the numbers", "here are the numbers")
    share = post.get("share_line", "Send this to your F1 group chat")

    # --- hook layer: big centred headline
    hook = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hook)
    size = 170
    while size > 90:
        hl = _wrap(hd, hook_head, anton(size), X1 - X0 + 60)
        if len(hl) <= 4:
            break
        size -= 8
    block_h = len(hl) * int(size * 1.05)
    y = RH // 2 - block_h // 2 - 40
    kf = _fit(hd, " ".join(kicker), lambda s: mont(s, 800), X1 - X0 + 60, 30, 18)
    hd.text((X0, y - 60), " ".join(kicker), font=kf, fill=design.RED)
    for ln in hl:
        hd.text((X0, y), ln, font=anton(size), fill=WHITE)
        bottom = hd.textbbox((X0, y), ln, font=anton(size))[3]
        y += int(size * 1.05)
    y = bottom + 30
    for ln in _wrap(hd, hook_sub, mont(40, 500), X1 - X0)[:2]:
        hd.text((X0, y), ln, font=mont(40, 500), fill=(200, 204, 214))
        y += 54

    # --- compact header for the data scene
    header = Image.new("RGBA", (RW, 360), (0, 0, 0, 0))
    hh = ImageDraw.Draw(header)
    hh.text((X0, 10), " ".join(kicker), font=_fit(hh, " ".join(kicker), lambda s: mont(s, 800), X1 - X0 + 60, 26, 16), fill=design.RED)
    size = 96
    while size > 56:
        cl = _wrap(hh, head, anton(size), X1 - X0 + 40)
        if len(cl) <= 2:
            break
        size -= 6
    y = 50
    for ln in cl[:2]:
        hh.text((X0, y), ln, font=anton(size), fill=WHITE)
        bottom = hh.textbbox((X0, y), ln, font=anton(size))[3]
        y += int(size * 1.05)
    y = bottom + 18
    for ln in _wrap(hh, post["subline"], mont(32, 500), X1 - X0)[:1]:
        hh.text((X0, y), ln, font=mont(32, 500), fill=(200, 204, 214))
        y += 44
    header_h = y + 24

    # --- hero block (big number / date / year), then the rows
    y_cursor = TOP + header_h
    hero_tile, hero_y = None, None
    if hero:
        hero_h = 250 if hero.get("num") is not None else 210
        hero_tile = Image.new("RGBA", (X1 - X0 + 86, hero_h), (0, 0, 0, 0))
        hdz = ImageDraw.Draw(hero_tile)
        hdz.rounded_rectangle([0, 0, hero_tile.width, hero_h - 16], radius=22, fill=design.PANEL)
        if hero.get("colour"):
            hdz.rounded_rectangle([0, 0, 14, hero_h - 16], radius=7, fill=hero["colour"])
        lbl = " ".join(hero["label"].upper())
        hdz.text((40, 26), lbl, font=_fit(hdz, lbl, lambda s: mont(s, 800), hero_tile.width - 70, 22, 14), fill=design.GREY)
        if hero.get("last"):
            nx = 330
            hdz.text((nx, 120), (hero["first"] + " ") if hero["first"] else "", font=mont(34, 500), fill=(200, 204, 214), anchor="ls")
            lf = _fit(hdz, hero["last"].upper(), lambda s: anton(s), hero_tile.width - nx - 30, 74, 40)
            hdz.text((nx, 196), hero["last"].upper(), font=lf, fill=WHITE, anchor="ls")
        hero_y = y_cursor
        y_cursor += hero_h
    avail = BOTTOM - y_cursor
    n = max(len(rows), 1)
    row_h = int(min(124, max(64, avail / n)))
    while row_h * n > avail and n > 3:  # too many rows for the safe zone: drop the tail
        rows = rows[:-1]
        n = len(rows)
    tiles = [_row_tile(r, X1 - X0 + 86, row_h) for r in rows]
    row_w = X1 - X0 + 86

    # --- outro banner: follow + share, over the data (keeps people watching to the end and looping)
    outro = Image.new("RGBA", (row_w, 190), (0, 0, 0, 0))
    od = ImageDraw.Draw(outro)
    od.rounded_rectangle([0, 0, row_w, 180], radius=28, fill=(12, 14, 20, 255))
    od.rounded_rectangle([0, 0, 14, 180], radius=7, fill=design.RED)
    od.text((40, 36), "FOLLOW  " + cfg["handle"], font=mont(40, 800), fill=design.RED)
    teaser = post.get("teaser") or share
    for j, ln in enumerate(_wrap(od, teaser, mont(30, 600), row_w - 80)[:2]):
        od.text((40, 96 + j * 40), ln, font=mont(30, 600), fill=WHITE)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}",
           "-r", str(FPS), "-i", "-"]
    if audio and Path(audio).exists():
        cmd += ["-stream_loop", "-1", "-i", str(audio), "-af", f"afade=t=out:st={seconds - 1.2}:d=1.2"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-shortest", "-t", str(seconds),
            "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    total = int(seconds * FPS)
    hook_frame = None
    for fi in range(total):
        t = fi / FPS
        frame = bg.copy()
        # moving speed lines (faster during the hook)
        off = int((t * (900 if t < hook_end else 260)) % RW)
        frame.paste(lines.crop((off, 0, off + RW, RH)), (0, 0), lines.crop((off, 0, off + RW, RH)))
        d = ImageDraw.Draw(frame)
        # progress bar + handle
        d.rectangle([0, 0, int(RW * t / seconds), 8], fill=design.RED)
        d.text((X0, 190), cfg["handle"], font=mont(28, 800), fill=(200, 204, 214))

        if t < hook_end + 0.35:
            # HOOK: punch in (scale + fade), then fly up and fade out
            p_in = ease_back(t / 0.45)
            p_out = ease_out((t - hook_end) / 0.35) if t > hook_end else 0
            scale = 0.92 + 0.08 * p_in   # zoom in (never crops the headline)
            alpha = 1 - p_out          # visible from the very first frame (the preview frame matters)
            layer = hook if abs(scale - 1) < 0.005 else hook.resize((int(RW * scale), int(RH * scale)))
            ox, oy = (RW - layer.width) // 2, (RH - layer.height) // 2 - int(400 * p_out)
            if alpha > 0:
                a = layer.getchannel("A").point(lambda v: int(v * alpha))
                frame.paste(layer, (ox, oy), a)
        if t >= hook_end:
            # DATA: header slides down from the top
            ph = ease_out((t - hook_end) / 0.4)
            a = header.getchannel("A").point(lambda v: int(v * ph))
            frame.paste(header, (0, TOP - int(60 * (1 - ph))), a)
            t0 = hook_end + 0.3
            if hero_tile is not None:
                pr = ease_out((t - t0) / 0.45)
                if pr > 0:
                    tile = hero_tile.copy()
                    td = ImageDraw.Draw(tile)
                    if hero.get("num") is not None:
                        v = hero["num"] * ease_out((t - t0) / 1.0)
                        txt = str(int(round(v))) if float(hero["num"]).is_integer() else f"{v:.2f}"
                        td.text((40, 150), txt, font=anton(150), fill=design.HIGHLIGHT, anchor="lm")
                    else:
                        td.text((40, 128), hero["text"], font=anton(112 if len(hero["text"]) > 4 else 124), fill=design.RED, anchor="lm")
                    ta = tile.getchannel("A").point(lambda v: int(v * pr))
                    frame.paste(tile, (X0 - 20 + int(120 * (1 - pr)), hero_y), ta)
                t0 += beat
            for i, (r, tile) in enumerate(zip(rows, tiles)):
                ts = t0 + i * stagger
                p = ease_out((t - ts) / 0.38)
                if p <= 0:
                    continue
                y = y_cursor + i * row_h
                x = X0 - 20 + int(260 * (1 - p))
                ta = tile.getchannel("A").point(lambda v: int(v * p))
                frame.paste(tile, (x, y), ta)
                if r.get("section"):
                    continue
                # bar grows along the bottom of the row
                if r.get("frac") is not None:
                    pb = ease_out((t - ts - 0.15) / 0.7)
                    bx0, by = x + 34, y + row_h - 18
                    full = row_w - 70
                    if r.get("split"):
                        mid = bx0 + int(full * r["frac"])
                        d.rectangle([bx0, by, bx0 + int((mid - bx0) * pb), by + 6], fill=r["colour"])
                        d.rectangle([mid, by, mid + int((bx0 + full - mid) * pb), by + 6], fill=(70, 74, 86))
                    else:
                        d.rectangle([bx0, by, bx0 + int(full * r["frac"] * pb), by + 6], fill=r["colour"])
                # value (counts up)
                val = _value_text(r, (t - ts - 0.1) / 0.9)
                if val:
                    vf = _fit(d, val, lambda s: mont(s, 800), 220, int(row_h * 0.36), 22)
                    col = design.HIGHLIGHT if r.get("pos") == "1" and not r.get("medal") else WHITE
                    d.text((x + row_w - 26, y + row_h // 2 - 2), val, font=vf, fill=col, anchor="rm")
                # P1 pulse once everything is in
                if r.get("pos") == "1" and t > t0 + len(rows) * stagger + 0.3:
                    k = 0.5 + 0.5 * abs(__import__("math").sin((t - t0) * 3.2))
                    d.rounded_rectangle([x - 2, y + 4, x + row_w + 2, y + row_h - 4], radius=19,
                                        outline=tuple(int(c * k) for c in design.HIGHLIGHT), width=3)
        if t >= outro_start:
            po = ease_back((t - outro_start) / 0.4)
            a = outro.getchannel("A").point(lambda v: int(v * min(1, (t - outro_start) / 0.2)))
            frame.paste(outro, (X0 - 20, BOTTOM - 200 + int(120 * (1 - po))), a)
        if fi == int(0.7 * FPS):
            hook_frame = frame.copy()  # grid/search thumbnail: the big headline
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to build the Reel")
    # Cover image for Instagram: the finished data scene
    cover = Path(str(out_path).replace(".mp4", "-cover.jpg"))
    hook_frame.save(cover, "JPEG", quality=93)
    return out_path
