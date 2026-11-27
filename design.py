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
RED = (232, 32, 40)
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
            d.line([(i + 700, 0), (i + 700 + 380, 380)], fill=(17, 19, 26), width=10)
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

    def row(self, y, h, pos, colour, name, sub, value, frac=None, value_col=WHITE):
        d = self.d
        d.rounded_rectangle([M, y, W - M, y + h - 8], radius=10, fill=PANEL)
        if frac is not None:
            x1 = M + 8 + int((W - 2 * M - 16) * max(0.02, min(frac, 1)))
            d.rounded_rectangle([M + 8, y + h - 18, x1, y + h - 12], radius=3, fill=colour)
        d.rectangle([M, y, M + 8, y + h - 8], fill=colour)
        mid = y + (h - 8) // 2
        d.text((M + 30, mid), str(pos), font=anton(int(h * 0.5)), fill=WHITE if pos != 1 else RED, anchor="lm")
        x = M + 110
        vf = mont(int(h * 0.34), 800)
        vw = d.textlength(value, font=vf)
        nf = self.fit_text(name.upper(), lambda s: mont(s, 800), W - M - 30 - vw - 30 - x, int(h * 0.34))
        if sub and h >= 74:
            d.text((x, mid - 4), name.upper(), font=nf, fill=WHITE, anchor="ls")
            d.text((x, mid + 6), sub, font=mont(int(h * 0.24), 500), fill=GREY, anchor="lt")
        else:
            d.text((x, mid), name.upper(), font=nf, fill=WHITE, anchor="lm")
        d.text((W - M - 26, mid), value, font=vf, fill=value_col, anchor="rm")

    def save(self, path):
        self.img.save(path, "JPEG", quality=93)


def _rows_layout(card, n, max_h=96):
    h = min(max_h, (card.bottom - card.top) // max(n, 1))
    return h


# ----------------------------------------------------------------------------- post types
def race_result(card, snap, _):
    lr = snap["last_race"]
    rows = lr["results"][:10]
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
            col = GREEN if delta > 0 else RED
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
    d.text((M + 44, y + 135), big, font=anton(150), fill=RED, anchor="lm")
    bx = M + 80 + d.textlength(big, font=anton(150))
    nf = card.fit_text(lead["name"].upper(), lambda s: anton(s), W - M - 40 - bx, 64, 30)
    d.text((bx, y + 125), lead["name"].upper(), font=nf, fill=WHITE, anchor="ls")
    d.text((bx, y + 142), f"{lead['team']}  ·  {lead['starts']} starts", font=mont(28, 500), fill=GREY, anchor="lt")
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
    d.text((M, y), when, font=anton(100), fill=RED)
    d.text((M, y + 126), f"{nx['circuit']}  ·  {nx['locality']}, {nx['country']}", font=mont(28, 600), fill=GREY)
    y += 180
    sess = list(nx["sessions"].items())[-4:]
    d.rounded_rectangle([M, y, W - M, y + 60 + 58 * len(sess)], radius=14, fill=PANEL)
    d.text((M + 30, y + 22), card.spaced(f"SCHEDULE ({card.cfg['display_timezone_label']})"), font=mont(20, 800), fill=GREY)
    yy = y + 64
    for label, iso in sess:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(tz)
        d.text((M + 30, yy), label.upper(), font=mont(30, 800), fill=WHITE if label != "Race" else RED)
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
            d.rectangle([M, y + 6, M + 8, y + 44], fill=card.team(w["team_id"]))
            d.text((M + 28, y + 25), w["season"], font=anton(34), fill=GREY, anchor="lm")
            d.text((M + 120, y + 25), w["name"].upper(), font=mont(27, 800), fill=WHITE, anchor="lm")
            d.text((W - M, y + 25), w["team"], font=mont(24, 500), fill=GREY, anchor="rm")
            y += 54
        if hist["most_wins"]:
            mw = hist["most_wins"][0]
            d.text((M, y + 10), f"Most wins here: {mw['name']} ({mw['wins']})  ·  {hist['races_held']} races held",
                   font=mont(26, 600), fill=RED)


RENDERERS = {
    "race_result": race_result, "driver_standings": driver_standings,
    "constructor_standings": constructor_standings, "stat_spotlight": stat_spotlight,
    "head_to_head": head_to_head, "race_preview": race_preview,
}
KICKERS = {
    "race_result": "Race result", "driver_standings": "Drivers' championship",
    "constructor_standings": "Constructors' championship", "stat_spotlight": "Stat spotlight",
    "head_to_head": "Teammate quali head-to-head", "race_preview": "Race week",
}


def _n(v):
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def render(cfg, snap, post, path):
    kicker = KICKERS[post["post_type"]]
    if post["post_type"] == "race_result":
        kicker = f"{snap['last_race']['race']}  ·  result"
    elif post["post_type"] == "race_preview":
        kicker = snap["next_race"]["race"]
    card = Card(cfg, snap, kicker, post["headline"], post["subline"])
    RENDERERS[post["post_type"]](card, snap, post)
    card.save(path)
