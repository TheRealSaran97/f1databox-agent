"""Instagram Insights loop: learn which Reels actually work.

Every 12 hours the agent:
  1. reads each Reel's insights from the last 30 days (views, reach, likes, comments, shares, saves,
     average watch time),
  2. records the follower count, and credits each day's follower change to that day's Reel(s),
  3. scores every Reel against the account's own median (views, engagement, followers gained),
  4. averages the scores by post type, 3D scene and who made it (user script vs agent),
  5. writes insights.json (data) and insights.md (readable summary).

writer.choose() then steers the agent's own daily picks toward the post types that score best,
while still exploring others (see choose_weighted)."""
import datetime as dt
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "insights.json"
SUMMARY = ROOT / "insights.md"
METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
           "ig_reels_avg_watch_time"]
PERMISSION_HINTS = ("(#10)", "(#200)", "permission", "not authorized")  # (#100) = deleted/missing media, not a permission problem


def load():
    try:
        return json.loads(FILE.read_text())
    except Exception:  # noqa: BLE001
        return {"posts": {}, "followers": [], "scores": {}, "updated": None, "error": None}


def due(now, hours=12):
    last = load().get("updated")
    return not last or (now - dt.datetime.fromisoformat(last)).total_seconds() >= hours * 3600


def _media_metrics(ig, media_id):
    """All metrics in one call; if the API refuses the set, ask one by one and keep what works."""
    try:
        res = ig.call("GET", f"{media_id}/insights", metric=",".join(METRICS))
        return {i["name"]: i["values"][0]["value"] for i in res.get("data", [])}, None
    except RuntimeError as e:
        if any(h in str(e) for h in PERMISSION_HINTS) and "metric" not in str(e).lower():
            return None, str(e)
    out = {}
    for m in METRICS:
        try:
            res = ig.call("GET", f"{media_id}/insights", metric=m)
            for i in res.get("data", []):
                out[i["name"]] = i["values"][0]["value"]
        except RuntimeError:
            continue
    return out, None


def collect(cfg, history, now, ig, log=print):
    data = load()
    today = now.date().isoformat()
    try:  # follower snapshot (latest value per day)
        acct = ig.call("GET", ig.uid, fields="followers_count,media_count")
        data["followers"] = [f for f in data["followers"] if f["date"] != today]
        data["followers"].append({"date": today, "count": acct.get("followers_count"), "at": now.isoformat()})
        data["followers"].sort(key=lambda f: f["date"])
    except Exception as e:  # noqa: BLE001
        log(f"Insights: follower count unavailable ({str(e)[:120]})")
    since = (now.date() - dt.timedelta(days=30)).isoformat()
    error = None
    n = 0
    for h in history:
        mid = h.get("media_id")
        if not mid or h.get("date", "") < since:
            continue
        metrics, err = _media_metrics(ig, mid)
        if err:
            error = err
            break
        data["posts"][mid] = {
            "date": h["date"], "time": h.get("time"), "post_type": h.get("post_type"), "kind": h.get("kind"),
            "subject": h.get("subject"), "scene": h.get("scene"), "headline": h.get("headline"),
            "permalink": h.get("permalink"), "made_by": h.get("made_by") or ("user script" if h.get("by_user") else "agent"),
            "metrics": metrics, "checked": now.isoformat()}
        n += 1
    data["error"] = error
    _credit_followers(data)
    _score(data)
    data["updated"] = now.isoformat()
    FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    SUMMARY.write_text(summary(data))
    log(f"Insights: updated {n} Reels" + (f"; ERROR {error[:150]}" if error else ""))
    return data


def _credit_followers(data):
    """Follower change from one day's snapshot to the next is credited to that day's Reel(s)."""
    snaps = {f["date"]: f["count"] for f in data["followers"] if f.get("count") is not None}
    days = sorted(snaps)
    for a, b in zip(days, days[1:]):
        gained = snaps[b] - snaps[a]
        posts = [p for p in data["posts"].values() if p["date"] == a]
        for p in posts:
            p["followers_gained"] = round(gained / len(posts), 1)


def _score(data):
    posts = [p for p in data["posts"].values() if p.get("metrics")]
    if not posts:
        return

    def g(p, k):
        return float(p["metrics"].get(k) or 0)

    views = [g(p, "views") or g(p, "reach") for p in posts]
    med_v = statistics.median([v for v in views if v] or [1])
    ers = []
    for p in posts:
        v = g(p, "views") or g(p, "reach") or 1
        p["engagement_rate"] = round((g(p, "likes") + 2 * g(p, "comments") + 3 * g(p, "shares") + 3 * g(p, "saved")) / v, 4)
        ers.append(p["engagement_rate"])
    med_er = statistics.median([e for e in ers if e] or [0.01]) or 0.01
    for p in posts:
        v = g(p, "views") or g(p, "reach")
        p["score"] = round(0.45 * (v / med_v) + 0.35 * (p["engagement_rate"] / med_er)
                           + 0.20 * max(0.0, p.get("followers_gained", 0)), 2)
    scores = {}
    for key in ("post_type", "scene", "made_by", "subject"):
        groups = {}
        for p in posts:
            if p.get(key):
                groups.setdefault(p[key], []).append(p["score"])
        scores[key] = {k: {"avg": round(sum(v) / len(v), 2), "n": len(v)} for k, v in groups.items()}
    data["scores"] = scores


def summary(data):
    posts = sorted((p for p in data["posts"].values() if p.get("score") is not None), key=lambda p: -p["score"])
    f = [x for x in data["followers"] if x.get("count") is not None]
    lines = ["# What's working (Instagram Insights)", "", f"Updated: {data.get('updated') or 'never'}", ""]
    if data.get("error"):
        lines += ["**Insights blocked:** the access token can't read insights. Error: `" + data["error"][:200] + "`", ""]
    if f:
        lines.append(f"**Followers:** {f[-1]['count']}" + (f" ({f[-1]['count'] - f[0]['count']:+d} since {f[0]['date']})" if len(f) > 1 else ""))
        lines.append("")
    if posts:
        lines += ["## Top Reels", "", "| Score | Date | Type | Views | Likes | Shares | Saves | Followers | Reel |", "|---|---|---|---|---|---|---|---|---|"]
        for p in posts[:10]:
            m = p["metrics"]
            lines.append(f"| {p['score']} | {p['date']} | {p['post_type']} | {m.get('views', m.get('reach', '-'))} | {m.get('likes', '-')} | "
                         f"{m.get('shares', '-')} | {m.get('saved', '-')} | {p.get('followers_gained', '-')} | [open]({p.get('permalink')}) |")
        for key, title in (("post_type", "By post type"), ("scene", "By 3D scene"), ("made_by", "User scripts vs agent")):
            s = (data.get("scores") or {}).get(key) or {}
            if s:
                lines += ["", f"## {title}", ""] + [f"- **{k}**: score {v['avg']} ({v['n']} Reels)" for k, v in
                                                     sorted(s.items(), key=lambda kv: -kv[1]["avg"])]
    lines += ["", "Score = 45% views vs your median + 35% engagement (likes, 2×comments, 3×shares, 3×saves per view) "
              "vs your median + 20% followers gained that day. 1.0 = an average Reel for this account."]
    return "\n".join(lines) + "\n"


def choose_weighted(types, history, today, explore=0.3):
    """Pick the agent's next daily post type: usually the best-scoring allowed type (needs 2+ Reels of data),
    sometimes (explore) the least recently used one, so new formats still get tried."""
    scores = (load().get("scores") or {}).get("post_type") or {}
    known = {t: scores[t]["avg"] for t in types if t in scores and scores[t]["n"] >= 2}
    rnd = random.Random(today)
    if len(known) < 2 or rnd.random() < explore:
        return None  # caller falls back to least-recently-used
    return max(known, key=known.get)
