"""Renders f1.databox data cards (1080x1350, Instagram 4:5)."""
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
M = 72
FONTS = Path(__file__).parent / "fonts"
BG = (11, 13, 18)
PANEL = (24, 27, 35)
WHITE = (245, 246, 248)
GREY = (140, 146, 160)
RED = (232, 32, 40)        # brand accent (kickers, handle, buttons): set by the theme
HIGHLIGHT = (255, 196, 0)  # race moments: P1, pole time, hero numbers
NEG = (232, 32, 40)        # "lost places" arrows stay red in every theme
STRIPE = (17, 19, 26)
ON_ACCENT = (245, 246, 248)

THEMES = {
    # name:  background,     panels,          small text,       brand accent,    race-moment highlight
    "classic": ((11, 13, 18), (24, 27, 35), (165, 170, 184), (232, 32, 40), (255, 196, 0)),
    "cyan":    ((7, 12, 22), (18, 27, 42), (160, 178, 198), (0, 224, 255), (255, 59, 48)),
    "lime":    ((8, 8, 8), (26, 26, 26), (172, 172, 172), (184, 255, 46), (255, 59, 48)),
    "amber":   ((16, 13, 10), (34, 28, 22), (184, 170, 152), (255, 168, 38), (255, 59, 48)),
}


def apply_theme(name):
    """Switch every colour used by the cards and Reels (config.yaml -> theme)."""
    global BG, PANEL, GREY, RED, HIGHLIGHT, STRIPE, ON_ACCENT
    bg, panel, grey, accent, hi = THEMES.get(name, THEMES["classic"])
    BG, PANEL, GREY, RED, HIGHLIGHT = bg, panel, grey, accent, hi
    STRIPE = tuple(min(255, c + 7) for c in bg)
    lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
    ON_ACCENT = (10, 12, 16) if lum > 150 else (245, 246, 248)   # readable text on accent buttons
GREEN = (46, 204, 113)
PURPLE = (170, 90, 255)

METRIC_LABELS = {
    "wins": "Wins", "podiums": "Podiums", "poles": "Pole positions", "front_rows": "Front-row starts",
    "points_finishes": "Points finishes", "dnfs": "Retirements (DNF)", "fastest_laps": "Fastest laps",
    "positions_gained": "Places gained (grid to flag)", "avg_finish": "Average finish (lower is better)",
}
_cache = {}


def anton(size):
    return _cache.setdefault(("a", size), ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), size))


def mont(size, weight=500):
    key = ("m", size, weight)
    if key not in _cache:
        f = ImageFont.truetype(str(FONTS / "Montserrat.ttf"), size)
        f.set_variation_by_axes([weight])
        _cache[key] = f
    return _cache[key]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


class Card:
    def __init__(self, cfg, snap, kicker, headline, subline):
        self.cfg, self.snap = cfg, snap
        self.img = Image.new("RGB", (W, H), BG)
        self.d = ImageDraw.Draw(self.img)
        d = self.d
        for i in range(-H, W, 28):  # faint diagonal speed lines, top-right
            d.line([(i + 700, 0), (i + 700 + 380, 380)], fill=STRIPE, width=10)
        d.rectangle([0, 0, W, 10], fill=RED)
        d.text((M, 52), cfg["handle"], font=mont(30, 800), fill=WHITE)
        right = f"{snap['season']}  ·  ROUND {snap['round']}/{snap['total_rounds']}"
        d.text((W - M - d.textlength(right, font=mont(26, 600)), 56), right, font=mont(26, 600), fill=GREY)
        d.text((M, 120), self.spaced(kicker.upper()), font=mont(26, 800), fill=RED)
        y = 160
        size, lines = 112, []
        while size >= 60:
            lines = self.wrap(headline.upper(), anton(size), W - 2 * M)
            if len(lines) <= 2:
                break
            size -= 6
        for ln in lines[:2]:
            d.text((M, y), ln, font=anton(size), fill=WHITE)
            bottom = d.textbbox((M, y), ln, font=anton(size))[3]
            y += int(size * 1.12)
        y = bottom + 22
        for ln in self.wrap(subline, mont(32, 500), W - 2 * M)[:2]:
            d.text((M, y), ln, font=mont(32, 500), fill=GREY)
            y += 42
        self.top = y + 34
        self.blocks = []  # content regions, revealed one by one in Reels
        self.bottom = H - 110
        d.line([(M, H - 88), (W - M, H - 88)], fill=(40, 44, 56), width=2)
        d.text((M, H - 66), "DATA: JOLPICA-F1 API", font=mont(22, 600), fill=GREY)
        cta = "SAVE · SHARE · FOLLOW"
        d.text((W - M - d.textlength(cta, font=mont(22, 800)), H - 66), cta, font=mont(22, 800), fill=RED)

    @staticmethod
    def spaced(s):
        return " ".join(s).replace("   ", "  ")

    def wrap(self, text, font, max_w):
        lines, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if self.d.textlength(t, font=font) <= max_w:
                cur = t
            else:
                lines.append(cur)
                cur = w
        return lines + [cur] if cur else lines

    def team(self, team_id):
        return rgb(self.cfg["team_colours"].get(team_id, "#8a8f99"))

    def fit_text(self, text, font_fn, max_w, start, minimum=16):
        size = start
        while size > minimum and self.d.textlength(text, font=font_fn(size)) > max_w:
            size -= 2
        return font_fn(size)

    def row(self, y, h, pos, colour, name, sub, value, frac=None, value_col=WHITE, person=True):
        d = self.d
        self.blocks.append((y, y + h))
        d.rounded_rectangle([M, y, W - M, y + h - 8], radius=10, fill=PANEL)
        if frac is not None:
            x1 = M + 8 + int((W - 2 * M - 16) * max(0.02, min(frac, 1)))
            d.rounded_rectangle([M + 8, y + h - 18, x1, y + h - 12], radius=3, fill=colour)
        d.rectangle([M, y, M + 8, y + h - 8], fill=colour)
        mid = y + (h - 8) // 2
        d.text((M + 30, mid), str(pos), font=anton(int(h * 0.5)), fill=WHITE if pos != 1 else HIGHLIGHT, anchor="lm")
        x = M + 110
        vf = mont(int(h * 0.36), 800)
        vw = d.textlength(value, font=vf)
        # F1-TV style: small first name + bold SURNAME (much easier to read than all-caps)
        parts = name.split()
        first, last = (" ".join(parts[:-1]) + " ", parts[-1].upper()) if len(parts) > 1 and sub and person \
            else ("", name.upper())
        room = W - M - 30 - vw - 30 - x
        size = int(h * 0.38)
        while size > 16 and d.textlength(first, font=mont(int(size * 0.8), 500)) + d.textlength(last, font=mont(size, 800)) > room:
            size -= 2
        lf, ff = mont(size, 800), mont(int(size * 0.8), 500)
        has_sub = sub and h >= 74
        anchor = "ls" if has_sub else "lm"
        yy = mid - 4 if has_sub else mid
        if first:
            d.text((x, yy), first, font=ff, fill=(200, 204, 214), anchor=anchor)
        d.text((x + d.textlength(first, font=ff), yy), last, font=lf, fill=WHITE, anchor=anchor)
        if has_sub:
            d.text((x, mid + 6), sub, font=mont(max(18, int(h * 0.25)), 500), fill=(150, 156, 170), anchor="lt")
        d.text((W - M - 26, mid), value, font=vf, fill=value_col, anchor="rm")

    def save(self, path):
        self.img.save(path, "JPEG", quality=93)


def _rows_layout(card, n, max_h=96):
    h = min(max_h, (card.bottom - card.top) // max(n, 1))
    return h


# ----------------------------------------------------------------------------- post types
def race_result(card, snap, post):
    classification(card, snap["last_race"]["results"])


def sprint_result(card, snap, post):
    classification(card, snap["latest_sprint"]["results"])


def classification(card, results):
    rows = results[:10]
    h = _rows_layout(card, len(rows))
    for i, r in enumerate(rows):
        y = card.top + i * h
        val = r["time"]
        card.row(y, h, r["pos"], card.team(r["team_id"]), r["name"], r["team"], val)
        delta = r["grid"] - r["pos"] if r["grid"] else 0
        mid = y + (h - 8) // 2
        x = W - M - 26 - card.d.textlength(val, font=mont(int(h * 0.34), 800)) - 70
        if r["fastest_lap"]:
            card.d.rounded_rectangle([x - 70, mid - 16, x - 14, mid + 16], radius=6, fill=PURPLE)
            card.d.text((x - 42, mid), "FL", font=mont(20, 800), fill=WHITE, anchor="mm")
        if delta:
            col = GREEN if delta > 0 else NEG
            tri = [(x, mid + 8), (x + 16, mid + 8), (x + 8, mid - 8)] if delta > 0 else \
                  [(x, mid - 8), (x + 16, mid - 8), (x + 8, mid + 8)]
            card.d.polygon(tri, fill=col)
            card.d.text((x + 22, mid), str(abs(delta)), font=mont(22, 800), fill=col, anchor="lm")


def driver_standings(card, snap, _):
    rows = snap["driver_standings"][:10]
    lead = rows[0]["points"] or 1
    h = _rows_layout(card, len(rows))
    for i, r in enumerate(rows):
        gap = "LEADER" if i == 0 else f"-{_n(lead - r['points'])} to leader"
        card.row(card.top + i * h, h, r["pos"], card.team(r["team_id"]), r["name"],
                 f"{r['team']}  ·  {gap}", f"{_n(r['points'])} PTS", r["points"] / lead)


def constructor_standings(card, snap, _):
    rows = snap["constructor_standings"][:11]
    lead = rows[0]["points"] or 1
    h = _rows_layout(card, len(rows))
    for i, r in enumerate(rows):
        card.row(card.top + i * h, h, r["pos"], card.team(r["team_id"]), r["team"],
                 f"{r['wins']} win{'s' if r['wins'] != 1 else ''}", f"{_n(r['points'])} PTS", r["points"] / lead)


def stat_spotlight(card, snap, post):
    m = post.get("metric") or "wins"
    rev = m in ("avg_finish",)
    drivers = sorted(snap["season_stats"], key=lambda r: (r[m] if rev else -r[m], r["name"]))
    if m == "avg_finish":
        drivers = [r for r in drivers if r["starts"] >= max(3, snap["round"] // 2)]
    d = card.d
    lead = drivers[0]
    y = card.top
    d.rounded_rectangle([M, y, W - M, y + 230], radius=16, fill=PANEL)
    d.rectangle([M, y, M + 12, y + 230], fill=card.team(lead["team_id"]))
    d.text((M + 50, y + 26), card.spaced(METRIC_LABELS[m].upper())[:60], font=mont(22, 800), fill=GREY)
    big = _n(lead[m])
    d.text((M + 44, y + 135), big, font=anton(150), fill=HIGHLIGHT, anchor="lm")
    bx = M + 80 + d.textlength(big, font=anton(150))
    nf = card.fit_text(lead["name"].upper(), lambda s: anton(s), W - M - 40 - bx, 64, 30)
    d.text((bx, y + 125), lead["name"].upper(), font=nf, fill=WHITE, anchor="ls")
    d.text((bx, y + 142), f"{lead['team']}  ·  {lead['starts']} starts", font=mont(28, 500), fill=GREY, anchor="lt")
    card.blocks.append((y, y + 230))
    card.top = y + 254
    n = max(3, min(7, (card.bottom - card.top) // 78))
    rest = drivers[1:n + 1]
    h = _rows_layout(card, len(rest), 92)
    top_val = max(abs(r[m]) for r in drivers[:8]) or 1
    for i, r in enumerate(rest):
        frac = (min(drivers[:8], key=lambda x: x[m])[m] / r[m]) if rev and r[m] else abs(r[m]) / top_val
        card.row(card.top + i * h, h, i + 2, card.team(r["team_id"]), r["name"], r["team"], _n(r[m]), frac)


def head_to_head(card, snap, _):
    rows = snap["teammate_quali_h2h"]
    d = card.d
    h = _rows_layout(card, len(rows), 100)
    for i, r in enumerate(rows):
        y = card.top + i * h
        col = card.team(r["team_id"])
        card.blocks.append((y, y + h))
        d.rounded_rectangle([M, y, W - M, y + h - 10], radius=10, fill=PANEL)
        d.rectangle([M, y, M + 8, y + h - 10], fill=col)
        mid = y + (h - 10) // 2 - 6
        f = anton(int(h * 0.42))
        d.text((M + 30, mid), r["a"], font=f, fill=WHITE if r["a_wins"] >= r["b_wins"] else GREY, anchor="lm")
        d.text((W - M - 26, mid), r["b"], font=f, fill=WHITE if r["b_wins"] >= r["a_wins"] else GREY, anchor="rm")
        score = f"{r['a_wins']}  –  {r['b_wins']}"
        d.text((W // 2, mid), score, font=anton(int(h * 0.42)), fill=WHITE, anchor="mm")
        tf = mont(max(16, int(h * 0.2)), 700)
        d.text((M + 30 + d.textlength(r["a"], font=f) + 20, mid), r["team"].upper(), font=tf, fill=GREY, anchor="lm")
        tot = (r["a_wins"] + r["b_wins"]) or 1
        x0, x1, by = M + 30, W - M - 26, y + h - 26
        split = x0 + int((x1 - x0) * r["a_wins"] / tot)
        d.rectangle([x0, by, split, by + 6], fill=col if r["a_wins"] >= r["b_wins"] else GREY)
        d.rectangle([split, by, x1, by + 6], fill=col if r["b_wins"] > r["a_wins"] else GREY)


def race_preview(card, snap, _):
    nx = snap["next_race"]
    d = card.d
    tz = ZoneInfo(card.cfg["display_timezone"])
    y = card.top
    days = nx["days_to_race"]
    when = "RACE DAY" if days == 0 else ("TOMORROW" if days == 1 else f"IN {days} DAYS")
    card.blocks.append((y, y + 170))
    d.text((M, y), when, font=anton(100), fill=RED)
    d.text((M, y + 126), f"{nx['circuit']}  ·  {nx['locality']}, {nx['country']}", font=mont(28, 600), fill=GREY)
    y += 180
    sess = list(nx["sessions"].items())[-4:]
    card.blocks.append((y, y + 64 + 58 * len(sess)))
    d.rounded_rectangle([M, y, W - M, y + 60 + 58 * len(sess)], radius=14, fill=PANEL)
    d.text((M + 30, y + 22), card.spaced(f"SCHEDULE ({card.cfg['display_timezone_label']})"), font=mont(20, 800), fill=GREY)
    yy = y + 64
    for label, iso in sess:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(tz)
        d.text((M + 30, yy), label.upper(), font=mont(30, 800), fill=WHITE if label != "Race" else HIGHLIGHT)
        txt = t.strftime("%a %d %b  ·  %H:%M")
        d.text((W - M - 30, yy), txt, font=mont(30, 600), fill=WHITE, anchor="ra")
        yy += 58
    y = yy + 24
    hist = nx.get("history")
    if hist and hist["recent_winners"]:
        d.text((M, y), card.spaced("RECENT WINNERS HERE"), font=mont(20, 800), fill=GREY)
        y += 40
        room = card.bottom - y - (60 if hist["most_wins"] else 0)
        n = min(len(hist["recent_winners"]), max(1, room // 54))
        for w in hist["recent_winners"][:n]:
            card.blocks.append((y, y + 54))
            d.rectangle([M, y + 6, M + 8, y + 44], fill=card.team(w["team_id"]))
            d.text((M + 28, y + 25), w["season"], font=anton(34), fill=GREY, anchor="lm")
            d.text((M + 120, y + 25), w["name"].upper(), font=mont(27, 800), fill=WHITE, anchor="lm")
            d.text((W - M, y + 25), w["team"], font=mont(24, 500), fill=GREY, anchor="rm")
            y += 54
        if hist["most_wins"]:
            mw = hist["most_wins"][0]
            d.text((M, y + 10), f"Most wins here: {mw['name']} ({mw['wins']})  ·  {hist['races_held']} races held",
                   font=mont(26, 600), fill=RED)


def qualifying_result(card, snap, post):
    q = snap["latest_qualifying"]["results"][:10]
    h = _rows_layout(card, len(q))
    for i, r in enumerate(q):
        card.row(card.top + i * h, h, r["pos"], card.team(r["team_id"]), r["name"], r["team"],
                 r["time"] if i == 0 else r["gap"], value_col=HIGHLIGHT if i == 0 else WHITE)


def on_this_day(card, snap, post):
    ev = post["_otd"]
    d = card.d
    y = card.top
    card.blocks.append((y, y + 300))
    d.text((M, y - 10), ev["season"], font=anton(220), fill=RED)
    yb = d.textbbox((M, y - 10), ev["season"], font=anton(220))[3]
    d.text((M, yb + 18), f"{ev['circuit']}  ·  {ev['country']}", font=mont(28, 600), fill=GREY)
    y = yb + 90
    d.text((M, y), card.spaced("THE PODIUM"), font=mont(22, 800), fill=GREY)
    y += 44
    medals = [(255, 196, 0), (192, 197, 206), (205, 127, 50)]
    for i, r in enumerate(ev["podium"]):
        h = 120
        card.blocks.append((y, y + h))
        d.rounded_rectangle([M, y, W - M, y + h - 14], radius=12, fill=PANEL)
        d.rectangle([M, y, M + 10, y + h - 14], fill=card.team(r["team_id"]))
        d.ellipse([M + 34, y + 26, M + 88, y + 80], fill=medals[i])
        d.text((M + 61, y + 53), str(i + 1), font=anton(34), fill=BG, anchor="mm")
        d.text((M + 120, y + 50), r["name"].upper(), font=mont(38, 800), fill=WHITE, anchor="ls")
        d.text((M + 120, y + 62), r["team"], font=mont(26, 500), fill=GREY, anchor="lt")
        y += h


def _tiles(card, tiles, cols=2):
    """Grid of big-number stat tiles: [(label, value)]."""
    d = card.d
    rows = (len(tiles) + cols - 1) // cols
    gap = 22
    tw = (W - 2 * M - gap * (cols - 1)) // cols
    th = min(250, (card.bottom - card.top - gap * (rows - 1)) // max(rows, 1))
    for i, (label, value) in enumerate(tiles):
        x = M + (i % cols) * (tw + gap)
        y = card.top + (i // cols) * (th + gap)
        card.blocks.append((y, y + th))
        d.rounded_rectangle([x, y, x + tw, y + th], radius=18, fill=PANEL)
        d.rectangle([x, y + 18, x + 8, y + th - 18], fill=RED)
        vf = card.fit_text(str(value), lambda s: anton(s), tw - 60, int(th * 0.52), 40)
        d.text((x + 34, y + th * 0.42), str(value), font=vf, fill=WHITE, anchor="lm")
        d.text((x + 34, y + th * 0.8), label.upper(), font=mont(max(18, int(th * 0.1)), 800), fill=GREY, anchor="lm")


def news(card, snap, post):
    _tiles(card, post["_story"]["career_tiles"])


def news_season(card, snap, post):
    _tiles(card, post["_story"]["season_tiles"])


def report(card, snap, post):
    _tiles(card, post["_tiles"][:8])


def board(card, snap, post):
    rows = post["_board"]["rows"][:10]
    top = max(r["value"] for r in rows) or 1
    h = _rows_layout(card, len(rows))
    for i, r in enumerate(rows):
        card.row(card.top + i * h, h, i + 1, card.team(r["team_id"]), r["name"], r["team"], str(r["value"]), r["value"] / top)


def countdown(card, snap, post):
    cd = post["_countdown"]
    d = card.d
    y = card.top
    card.blocks.append((y, y + 220))
    d.text((M, y - 10), str(cd["days"]), font=anton(200), fill=HIGHLIGHT)
    d.text((M + d.textlength(str(cd["days"]), font=anton(200)) + 30, y + 120), "DAYS TO GO", font=mont(40, 800), fill=WHITE, anchor="ls")
    card.top = y + 250
    races = cd["races"]
    h = _rows_layout(card, len(races), 96)
    for i, r in enumerate(races):
        dd = dt.date.fromisoformat(r["date"])
        card.row(card.top + i * h, h, r["round"], RED, r["race"], r["country"], dd.strftime("%d %b"), person=False)


RENDERERS = {
    "driver_report": report, "team_report": report, "career_leaderboard": board, "season_countdown": countdown,
    "news": news, "news_season": news_season,
    "race_result": race_result, "result_update": race_result, "sprint_result": sprint_result, "qualifying_result": qualifying_result,
    "driver_standings": driver_standings, "constructor_standings": constructor_standings,
    "stat_spotlight": stat_spotlight, "head_to_head": head_to_head, "race_preview": race_preview,
    "on_this_day": on_this_day,
}
KICKERS = {
    "driver_report": "Season review", "team_report": "Season review", "career_leaderboard": "Grid legends  ·  all-time",
    "season_countdown": "Countdown",
    "news": "F1 news  ·  by the numbers", "news_season": "F1 news  ·  this season",
    "race_result": "Race result", "result_update": "Updated result", "sprint_result": "Sprint result", "qualifying_result": "Qualifying result",
    "driver_standings": "Drivers' championship", "constructor_standings": "Constructors' championship",
    "stat_spotlight": "Stat spotlight", "head_to_head": "Teammate quali head-to-head", "race_preview": "Race week",
    "on_this_day": "On this day",
}


def _n(v):
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _kicker(snap, ptype, post):
    if ptype in ("driver_report", "team_report") and post.get("_series"):
        k, n = post["_series"]
        return f"{snap['season']} report card  ·  {k} of {n}"
    if ptype == "news":
        return "F1 news  ·  " + ", ".join(post["_story"]["sources"][:3])
    if ptype == "race_result":
        return f"{snap['last_race']['race']}  ·  result"
    if ptype == "result_update":
        return f"{snap['last_race']['race']}  ·  updated result"
    if ptype == "sprint_result":
        return f"{snap['latest_sprint']['race']}  ·  sprint"
    if ptype == "qualifying_result":
        return f"{snap['latest_qualifying']['race']}  ·  qualifying"
    if ptype == "race_preview":
        return snap["next_race"]["race"]
    if ptype == "on_this_day":
        return f"On this day  ·  {post['_otd']['years_ago']} years ago"
    return KICKERS[ptype]


def build_card(cfg, snap, post, ptype=None, headline=None, subline=None):
    ptype = ptype or post["post_type"]
    card = Card(cfg, snap, _kicker(snap, ptype, post), headline or post["headline"], subline or post["subline"])
    RENDERERS[ptype](card, snap, post)
    return card


def render(cfg, snap, post, path):
    build_card(cfg, snap, post).save(path)


# ----------------------------------------------------------------------------- carousel slides
def _base(cfg):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for i in range(-H, W, 28):
        d.line([(i + 700, 0), (i + 700 + 380, 380)], fill=STRIPE, width=10)
    d.rectangle([0, 0, W, 10], fill=RED)
    d.text((M, 52), cfg["handle"], font=mont(30, 800), fill=WHITE)
    return img, d


def _wrap(d, text, font, max_w):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur] if cur else lines


def cover_slide(cfg, snap, post, path):
    """Slide 1: a big, bold hook that makes people swipe."""
    img, d = _base(cfg)
    kicker = _kicker(snap, post["post_type"], post).upper()
    head_text = post.get("cover_headline") or post["headline"]
    sub_text = post.get("cover_subline") or post["subline"]
    ks = Card.spaced(kicker)
    kf = 28
    while kf > 16 and d.textlength(ks, font=mont(kf, 800)) > W - 2 * M:
        kf -= 1
    d.text((M, 330), ks, font=mont(kf, 800), fill=RED)
    size = 190
    while size > 90:
        lines = _wrap(d, head_text.upper(), anton(size), W - 2 * M)
        if len(lines) <= 4:
            break
        size -= 10
    y = 390
    for ln in lines[:4]:
        d.text((M, y), ln, font=anton(size), fill=WHITE)
        bottom = d.textbbox((M, y), ln, font=anton(size))[3]
        y += int(size * 1.08)
    y = bottom + 36
    for ln in _wrap(d, sub_text, mont(38, 500), W - 2 * M)[:3]:
        d.text((M, y), ln, font=mont(38, 500), fill=GREY)
        y += 52
    d.rounded_rectangle([W - M - 260, H - 170, W - M, H - 100], radius=35, fill=RED)
    d.text((W - M - 130, H - 135), "SWIPE  →", font=mont(30, 800), fill=ON_ACCENT, anchor="mm")
    img.save(path, "JPEG", quality=93)


def cta_slide(cfg, snap, post, path):
    """Last slide: the share prompt (DM sends are Instagram's strongest reach signal)."""
    img, d = _base(cfg)
    d.text((M, 360), Card.spaced("BEFORE YOU GO"), font=mont(28, 800), fill=RED)
    y = 410
    for ln in _wrap(d, post.get("share_line", "Send this to your F1 group chat").upper(), anton(130), W - 2 * M)[:4]:
        d.text((M, y), ln, font=anton(130), fill=WHITE)
        y += 142
    y += 40
    for icon, text in (("1", "Save it for the next race"), ("2", post.get("question", "Tell us your take in the comments")),
                       ("3", f"Follow {cfg['handle']} for the numbers behind every race")):
        d.ellipse([M, y, M + 56, y + 56], fill=RED)
        d.text((M + 28, y + 28), icon, font=anton(30), fill=ON_ACCENT, anchor="mm")
        for j, ln in enumerate(_wrap(d, text, mont(32, 600), W - 2 * M - 90)[:2]):
            d.text((M + 86, y + 12 + j * 42), ln, font=mont(32, 600), fill=WHITE)
        y += 120
    img.save(path, "JPEG", quality=93)


EXTRA_SLIDES = {  # extra data slides added to carousels, per post type
    "race_result": [("driver_standings", "The title picture now", "Drivers' standings after this race")],
    "result_update": [],
    "news": [("news_season", "This season", "2026 so far")],
    "season_countdown": [],
    "career_leaderboard": [],
    "team_report": [],
    "driver_report": [],
    "sprint_result": [("driver_standings", "The title picture now", "Drivers' standings after the sprint")],
    "race_preview": [("driver_standings", "The title fight so far", "Drivers' standings coming into this weekend")],
    "driver_standings": [("constructor_standings", "And the teams?", "Constructors' standings")],
    "head_to_head": [("stat_spotlight:poles", "Who owns Saturday?", "Pole positions this season")],
    "stat_spotlight": [],
    "constructor_standings": [("driver_standings", "And the drivers?", "Drivers' standings")],
    "qualifying_result": [],
    "on_this_day": [],
}


def carousel(cfg, snap, post, folder, stem):
    """Cover hook + main data card + extra data + share prompt. Returns image paths."""
    paths = [folder / f"{stem}-1.jpg"]
    cover_slide(cfg, snap, post, paths[0])
    paths.append(folder / f"{stem}-2.jpg")
    render(cfg, snap, post, paths[1])
    for ptype, head, sub in EXTRA_SLIDES.get(post["post_type"], []):
        metric = None
        if ":" in ptype:
            ptype, metric = ptype.split(":")
        try:
            p = folder / f"{stem}-{len(paths) + 1}.jpg"
            build_card(cfg, snap, {**post, "metric": metric}, ptype, head, sub).img.save(p, "JPEG", quality=93)
            paths.append(p)
        except Exception:
            pass  # missing data for an extra slide: just skip it
    p = folder / f"{stem}-{len(paths) + 1}.jpg"
    cta_slide(cfg, snap, post, p)
    paths.append(p)
    return paths


# ----------------------------------------------------------------------------- Reels
RW, RH = 1080, 1920
FPS = 30


def _ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def reel(cfg, snap, post, out_path, seconds=11, audio=None, track_name=None):
    """Animated 9:16 Reel (motion.py). Falls back to the simpler wipe-in Reel if anything goes wrong."""
    r3 = cfg.get("reel_3d") or {}
    if r3.get("enabled"):
        import copy
        import reel3d
        tries = [cfg]
        light = copy.deepcopy(cfg)  # second try: lighter render settings
        light["reel_3d"].update(resolution_percent=50, samples=6)
        tries.append(light)
        last = None
        for c in tries:
            try:  # Blender 3D shots + scripted voiceover
                return reel3d.render(c, snap, post, out_path, audio=audio, track_name=track_name)
            except Exception as e:  # noqa: BLE001
                last = e
                print(f"Blender Reel attempt failed: {str(e)[:300]}")
        if r3.get("always", True):
            raise RuntimeError(f"Blender Reel failed twice; not posting a non-Blender Reel: {str(last)[:300]}")
        print("Using the 2D animated Reel instead")
    try:
        import motion
        return motion.render(cfg, snap, post, out_path, audio=audio, track_name=track_name)
    except Exception as e:  # noqa: BLE001
        print(f"Animated Reel failed ({e}); using the simple Reel instead")
        return reel_simple(cfg, snap, post, out_path, seconds, audio)


def reel_simple(cfg, snap, post, out_path, seconds=11, audio=None):
    """Animated 9:16 Reel: header first, then each row wipes in left-to-right (bars 'grow')."""
    import subprocess

    full = build_card(cfg, snap, post)
    blocks = full.blocks or [(full.top, full.bottom)]
    # Empty card = same header, no content
    empty = Card(cfg, snap, _kicker(snap, post["post_type"], post), post["headline"], post["subline"]).img
    frame_bg = Image.new("RGB", (RW, RH), BG)
    fd = ImageDraw.Draw(frame_bg)
    for i in range(-RH, RW, 28):
        fd.line([(i + 600, 0), (i + 600 + 500, 500)], fill=STRIPE, width=10)
    top_y = (RH - H) // 2
    hook = post.get("reel_hook", "F1 in numbers").upper()
    fd.text((RW // 2, top_y - 70), Card.spaced(hook)[:60], font=mont(30, 800), fill=RED, anchor="mm")
    share = post.get("share_line", "Send this to your F1 group chat").upper()
    for j, ln in enumerate(_wrap(fd, share, mont(34, 800), RW - 2 * M)[:2]):
        fd.text((RW // 2, top_y + H + 60 + j * 48), ln, font=mont(34, 800), fill=WHITE, anchor="mm")

    n = len(blocks)
    reveal_start, reveal_end = 0.8, seconds * 0.62   # seconds
    per = (reveal_end - reveal_start) / max(n, 1)
    total = int(seconds * FPS)
    audio_path = Path(audio) if audio else None
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}",
           "-r", str(FPS), "-i", "-"]
    if audio_path and audio_path.exists():
        cmd += ["-stream_loop", "-1", "-i", str(audio_path), "-af", f"afade=t=out:st={seconds - 1.5}:d=1.5"]
    else:  # silent track: Instagram expects an audio stream
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-shortest", "-t", str(seconds), "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    header_alpha_end = 0.6
    for f in range(total):
        t = f / FPS
        card = empty.copy()
        for i, (y0, y1) in enumerate(blocks):
            p = _ease((t - reveal_start - i * per) / (per * 1.6 + 0.25))
            if p <= 0:
                continue
            w = max(1, int(W * p))
            strip = full.img.crop((0, y0, w, y1))
            card.paste(strip, (0, y0))
        frame = frame_bg.copy()
        if t < header_alpha_end:  # fade the card in at the start
            card = Image.blend(Image.new("RGB", (W, H), BG), card, _ease(t / header_alpha_end))
        frame.paste(card, (0, top_y))
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to build the Reel")
    cover = Path(str(out_path).replace(".mp4", "-cover.jpg"))
    full.img.save(cover, "JPEG", quality=93)
    return out_path
