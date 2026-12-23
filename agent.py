"""f1.databox autonomous Instagram agent.

Each run: pull live F1 data -> decide what to post -> Claude writes it -> render data card -> publish.

    python agent.py              # full run
    python agent.py --dry-run    # everything except publishing
"""
import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import shutil

import requests
from zoneinfo import ZoneInfo
import yaml

import design
import explained
import insights
import f1data
import health
import news
import writer

ROOT = Path(__file__).parent
POSTS = ROOT / "posts"
HISTORY = ROOT / "history.json"
METRICS = list(design.METRIC_LABELS)


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# --------------------------------------------------------------------------- 1. DECIDE
EVENT_TYPES = ("race_result", "sprint_result", "qualifying_result")
CLAUDE_TYPES = {"race_result", "race_preview", "driver_standings", "constructor_standings", "head_to_head", "stat_spotlight"}


def plan(cfg, snap, history, now, force=False):
    """Decide what (if anything) to post on this run.

    Instant posts: race / sprint / qualifying results as soon as the data is published.
    Daily post: one regular post per day, at or after daily_post_hour (local time).
    Returns (types, reason, kind) or (None, reason, None).
    """
    today = now.date().isoformat()
    season = snap["season"]
    done = {(h["post_type"], h.get("season"), h.get("round")) for h in history}
    todays = [h for h in history if h["date"] == today]
    if len(todays) >= cfg.get("max_posts_per_day", 4):
        return None, "daily post cap reached", None
    lr, nx = snap["last_race"], snap["next_race"]

    # Instant: race result (only once the classification looks complete)
    if lr and snap["days_since_last_race"] is not None and snap["days_since_last_race"] <= 2 \
            and ("race_result", season, lr["round"]) not in done:
        ok, why = results_complete(lr["results"], "race")
        if ok:
            return ["race_result"], f"{lr['race']} result is out", "event"
        log(f"Race result not posted yet: {why}")
    # Correction: the official result changed after we posted it (e.g. post-race penalties)
    if lr and snap["days_since_last_race"] is not None and snap["days_since_last_race"] <= 3 \
            and ("result_update", season, lr["round"]) not in done:
        posted = [h for h in history if h["post_type"] in ("race_result", "result_update")
                  and h.get("season") == season and h.get("round") == lr["round"] and h.get("fingerprint")]
        current = fingerprint(lr["results"])
        if posted and current != posted[-1]["fingerprint"] and results_complete(lr["results"], "race")[0]:
            snap["_old_fp"] = posted[-1]["fingerprint"]
            return ["result_update"], f"{lr['race']} official result changed since we posted it", "event"
    # Instant: sprint / qualifying for the coming race (skip once that race is over)
    upcoming_round = nx["round"] if nx and int(nx["season"]) == season else None
    sp = snap.get("latest_sprint")
    if sp and sp["round"] == upcoming_round and ("sprint_result", season, sp["round"]) not in done:
        ok, why = results_complete(sp["results"], "sprint")
        if ok:
            return ["sprint_result"], f"{sp['race']} sprint result is out", "event"
        log(f"Sprint result not posted yet: {why}")
    q = snap.get("latest_qualifying")
    if q and q["round"] == upcoming_round and ("qualifying_result", season, q["round"]) not in done:
        ok, why = results_complete(q["results"], "qualifying")
        if ok:
            return ["qualifying_result"], f"{q['race']} qualifying result is out", "event"
        log(f"Qualifying result not posted yet: {why}")

    # Daily post
    if any(h["date"] == today and h.get("kind", "daily") == "daily" for h in history):
        return None, "today's daily post is already done", None
    if now.hour < cfg.get("daily_post_hour", 19) and not force:
        return None, f"waiting for {cfg.get('daily_post_hour', 19)}:00 for the daily post", None
    if nx and 0 <= nx["days_to_race"] <= 3 and ("race_preview", int(nx["season"]), nx["round"]) not in done:
        return ["race_preview"], f"{nx['race']} is in {nx['days_to_race']} day(s)", "daily"
    rnd = snap["round"]
    daily = [h for h in history if h.get("kind", "daily") == "daily"]
    last_types = [h["post_type"] for h in daily[-1:]]
    recent3 = [h["post_type"] for h in daily[-3:]]
    offseason = snap.get("rounds_remaining", 1) == 0 or not nx or nx["days_to_race"] > 30
    if offseason:
        pool = []
        if writer.report_queue(snap, history, "driver")[0]:
            pool.append("driver_report")
        if writer.report_queue(snap, history, "team")[0]:
            pool.append("team_report")
        pool.append("career_leaderboard")
        week_ago = (now.date() - dt.timedelta(days=7)).isoformat()
        if nx and not any(h["post_type"] == "season_countdown" and h["date"] >= week_ago for h in history):
            pool.append("season_countdown")
        if snap["teammate_quali_h2h"] and ("head_to_head", season, rnd) not in done:
            pool.append("head_to_head")
        pool.append("on_this_day")
        if "stat_spotlight" not in recent3:
            pool.append("stat_spotlight")
        reason = "off-season: season review series"
    else:
        pool = [t for t in ("driver_standings", "constructor_standings", "head_to_head") if (t, season, rnd) not in done]
        if not snap["teammate_quali_h2h"] and "head_to_head" in pool:
            pool.remove("head_to_head")
        pool.append("on_this_day")
        if "stat_spotlight" not in recent3:
            pool.append("stat_spotlight")
        reason = "regular day: pick the freshest angle"
    # variety: never repeat the previous daily post's type when there's an alternative
    pool = [t for t in pool if t not in last_types] or pool or ["stat_spotlight"]
    return pool, reason, "daily"


def results_complete(rows, kind, min_rows=15):
    """Hold result posts until the data looks complete: enough drivers, positions 1..10 in order,
    and a time for P1. Data feeds sometimes publish partial classifications first."""
    if not rows or len(rows) < min_rows:
        return False, f"only {len(rows or [])} drivers classified so far"
    if [r["pos"] for r in rows[:10]] != list(range(1, 11)):
        return False, "positions 1-10 are not complete yet"
    t = rows[0].get("time") or ""
    if not re.search(r"\d", t):
        return False, f"no {kind} time for P1 yet"
    return True, ""


def fingerprint(rows):
    """Top-10 order, to notice when the official result changes after we posted it."""
    return [r.get("code") or r["name"] for r in rows[:10]]


def unused_metrics(history):
    used = [h.get("metric") for h in history if h["post_type"] == "stat_spotlight"][-6:]
    fresh = [m for m in METRICS if m not in used]
    return fresh or METRICS


# --------------------------------------------------------------------------- 2. WRITE
def tool(types, metrics):
    return {
        "name": "create_post",
        "description": "Create today's f1.databox Instagram post.",
        "input_schema": {
            "type": "object",
            "properties": {
                "post_type": {"type": "string", "enum": types},
                "metric": {"type": "string", "enum": metrics,
                           "description": "Only for stat_spotlight: which season stat to rank drivers by."},
                "headline": {"type": "string", "description": "Punchy image headline, max 42 characters. The story, not a label."},
                "subline": {"type": "string", "description": "One supporting line under the headline, max 80 characters."},
                "caption": {"type": "string", "description": "Caption: hook line, 2-4 short lines of insight from the data, then a question to drive comments. No hashtags. Max 900 chars."},
                "hashtags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["post_type", "headline", "subline", "caption", "hashtags"],
        },
    }


def numbers_in(text):
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def check_numbers(post, data_text):
    """Every number the writer uses (except small counts and years) must exist in the data."""
    allowed = numbers_in(data_text)
    bad = []
    for n in numbers_in(" ".join([post["headline"], post["subline"], post["caption"]])):
        try:
            v = float(n)
        except ValueError:
            continue
        if v <= 10 or 1950 <= v <= 2100 or n in allowed or n.rstrip("0").rstrip(".") in allowed:
            continue
        bad.append(n)
    return bad


def write_post(cfg, snap, history, types, reason):
    import anthropic

    data = {k: v for k, v in snap.items() if k != "season_stats"}
    data["season_stats"] = snap["season_stats"]
    data_text = json.dumps(data, ensure_ascii=False)
    recent = [{k: h.get(k) for k in ("date", "post_type", "metric", "headline")} for h in history[-10:]]
    metrics = unused_metrics(history)
    prompt = f"""You run the Instagram account {cfg['handle']}: {cfg['account_description']}
Voice: {cfg['voice']}

Today is {snap['today']}. Situation: {reason}.
Allowed post types today: {types}
(race_result = top-10 classification of the last race; race_preview = countdown, session times and circuit history;
driver_standings / constructor_standings = championship table; head_to_head = teammate qualifying battles;
stat_spotlight = rank drivers by one season stat; pick the metric that tells the most interesting story today.
Metrics not used recently: {metrics})

Recent posts (avoid repeating angles or headlines): {json.dumps(recent)}

LIVE DATA (the image is drawn from this automatically):
{data_text}

Rules:
- ONLY state facts and numbers that appear in LIVE DATA (gaps are precomputed as gap_to_leader / gap_to_car_ahead).
  Don't do your own arithmetic, and never use outside knowledge for stats, results, records or news.
  If unsure, leave it out. An automatic checker rejects any number that isn't in the data.
- Find the story: a title fight, a gap, a surprise, a streak, a midfield battle. Lead with it.
- {cfg['hashtags_per_post']} hashtags: mix broad (#F1 #Formula1) with race/driver/team-specific ones.
Call create_post."""
    client = anthropic.Anthropic()
    msgs = [{"role": "user", "content": prompt}]
    for attempt in range(3):
        resp = client.messages.create(model=cfg["claude_model"], max_tokens=2500,
                                      tools=[tool(types, metrics)],
                                      tool_choice={"type": "tool", "name": "create_post"}, messages=msgs)
        block = next(b for b in resp.content if b.type == "tool_use")
        post = block.input
        if post["post_type"] == "stat_spotlight" and post.get("metric") not in METRICS:
            post["metric"] = metrics[0]
        bad = check_numbers(post, data_text)
        if not bad:
            return post
        log(f"Writer used numbers not in the data {bad}; asking for a fix")
        msgs += [{"role": "assistant", "content": resp.content},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                                               "content": f"These numbers are not in LIVE DATA: {bad}. Rewrite using only data values."}]}]
    raise RuntimeError("Writer kept using numbers that are not in the data.")


# --------------------------------------------------------------------------- 3. HOST
def host_files(cfg, paths):
    """Make files publicly reachable so Instagram can fetch them. Returns URLs."""
    if cfg["image_host"] == "imgbb":
        urls = []
        for path in paths:
            r = requests.post("https://api.imgbb.com/1/upload",
                              data={"key": os.environ["IMGBB_API_KEY"],
                                    "image": base64.b64encode(path.read_bytes()).decode()}, timeout=60)
            r.raise_for_status()
            urls.append(r.json()["data"]["url"])
        return urls
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    rels = [p.relative_to(ROOT).as_posix() for p in paths]
    subprocess.run(["git", "add", *rels], cwd=ROOT, check=True)
    subprocess.run(["git", "commit", "-m", f"Add media {paths[0].stem}"], cwd=ROOT, check=True)
    for attempt in range(3):
        if subprocess.run(["git", "push"], cwd=ROOT).returncode == 0:
            break
        subprocess.run(["git", "pull", "--rebase"], cwd=ROOT)
    urls = [f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}" for rel in rels]
    for url in urls:
        for _ in range(12):
            if requests.head(url, timeout=20).status_code == 200:
                break
            time.sleep(5)
        else:
            raise RuntimeError(f"Media never became reachable at {url} (is the repo public?)")
    return urls


# --------------------------------------------------------------------------- 4. PUBLISH
class Instagram:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = f"https://{cfg['graph_api_host']}/{cfg['graph_api_version']}"
        self.token = os.environ["IG_ACCESS_TOKEN"]
        self.uid = os.environ.get("IG_USER_ID", "").strip()
        if not self.uid:  # Unified login tokens: discover the Instagram account shared with the app
            accounts = self.call("GET", "me/assigned_instagram_accounts").get("data", [])
            if not accounts:
                raise RuntimeError("Token has no Instagram account assigned. Re-generate it for your account.")
            wanted = cfg["handle"].lstrip("@").lower()
            match = [a for a in accounts if str(a.get("username", "")).lower() == wanted]
            self.uid = (match or accounts)[0]["id"]

    def call(self, method, path, **params):
        params["access_token"] = self.token
        r = requests.request(method, f"{self.base}/{path}", params=params if method == "GET" else None,
                             data=params if method == "POST" else None, timeout=120)
        if not r.ok:
            raise RuntimeError(f"Instagram API error {r.status_code}: {r.text}")
        return r.json()

    def wait(self, container, minutes=10):
        for _ in range(minutes * 6):
            st = self.call("GET", container, fields="status_code,status")
            if st.get("status_code") == "FINISHED":
                return
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Container {container} failed: {st}")
            time.sleep(10)
        raise RuntimeError(f"Container {container} still processing after {minutes} min")

    def publish(self, container):
        self.wait(container)
        media_id = self.call("POST", f"{self.uid}/media_publish", creation_id=container)["id"]
        link = self.call("GET", media_id, fields="permalink").get("permalink", "")
        return media_id, link

    def already_posted(self, caption, hours=72):
        """Look at our recent Instagram posts; return the one that already carries this caption."""
        key = [ln.strip()[:90] for ln in caption.strip().split("\n") if ln.strip()][:3]
        data = self.call("GET", f"{self.uid}/media", fields="caption,timestamp,permalink", limit=15).get("data", [])
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
        for m in data:
            ts = dt.datetime.strptime(m["timestamp"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
            if ts >= cutoff and key and all(k in (m.get("caption") or "") for k in key):
                return m
        return None

    def image(self, url, caption):
        return self.publish(self.call("POST", f"{self.uid}/media", image_url=url, caption=caption)["id"])

    def carousel(self, urls, caption):
        children = []
        for url in urls[:10]:
            c = self.call("POST", f"{self.uid}/media", image_url=url, is_carousel_item="true")["id"]
            self.wait(c, 3)
            children.append(c)
        parent = self.call("POST", f"{self.uid}/media", media_type="CAROUSEL",
                           children=",".join(children), caption=caption)["id"]
        return self.publish(parent)

    def reel(self, video_path, caption, cover_url=None, audio_name=None, thumb_offset_ms=None, trial=None):
        params = dict(media_type="REELS", upload_type="resumable", caption=caption, share_to_feed="true")
        if cover_url:
            params["cover_url"] = cover_url
        elif thumb_offset_ms is not None:  # cover = this frame of the video (used for the end-card cover)
            params["thumb_offset"] = str(int(thumb_offset_ms))
        if audio_name:
            params["audio_name"] = audio_name[:60]  # names our original sound (shown on the Reel)
        if self.cfg.get("trial_reels") if trial is None else trial:
            params["trial_params"] = json.dumps({"graduation_strategy": "SS_PERFORMANCE"})
        made = self.call("POST", f"{self.uid}/media", **params)
        container = made["id"]
        upload_uri = made.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{self.cfg['graph_api_version']}/{container}"
        data = Path(video_path).read_bytes()
        r = requests.post(upload_uri, data=data, timeout=300, headers={
            "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(len(data))})
        if not r.ok:
            # Instagram sometimes rejects the direct upload ("ProcessingFailedError") for a valid file.
            # Fall back to letting Instagram fetch the video from a public URL.
            log(f"Direct Reel upload failed {r.status_code}: {r.text[:200]}; retrying with video_url")
            try:
                url = self._public_url(Path(video_path))
                params.pop("upload_type", None)
                container = self.call("POST", f"{self.uid}/media", video_url=url, **params)["id"]
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"Reel upload failed {r.status_code}: {r.text} (video_url fallback: {e})")
        return self.publish(container)

    def _public_url(self, path):
        """A public URL for a file in the repo (already pushed, or pushed now)."""
        repo = os.environ.get("GITHUB_REPOSITORY")
        if not repo:
            raise RuntimeError("no public host outside GitHub Actions")
        path = Path(path).resolve()
        rel = path.relative_to(ROOT).as_posix()
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=ROOT, capture_output=True).returncode == 0
        clean = tracked and not subprocess.run(["git", "status", "--porcelain", "--", rel], cwd=ROOT,
                                               capture_output=True, text=True).stdout.strip()
        if not clean:
            return host_files(self.cfg, [path])[0]
        subprocess.run(["git", "push"], cwd=ROOT)  # make sure the commit holding it is on GitHub
        url = f"https://raw.githubusercontent.com/{repo}/{os.environ.get('GITHUB_REF_NAME', 'main')}/{rel}"
        for _ in range(12):
            if requests.head(url, timeout=20).status_code == 200:
                break
            time.sleep(5)
        return url


def pick_music(cfg, post_type, seed="", history=()):
    """Choose the soundtrack for a Reel/Short: from the post type's shortlist in config.yaml,
    skipping the tracks used in the last two posts when there's an alternative."""
    import random
    m = cfg.get("music") or {}
    tracks = {k: ROOT / v for k, v in (m.get("tracks") or {}).items() if (ROOT / v).exists()}
    if not m.get("enabled") or not tracks:
        return None, None
    choice = (m.get("by_post_type") or {}).get(post_type) or m.get("default") or "random"
    options = sorted(tracks) if choice == "random" else ([choice] if isinstance(choice, str) else list(choice))
    options = [o for o in options if o in tracks] or sorted(tracks)
    recent = [h.get("music") for h in list(history)[-2:]]
    fresh = [o for o in options if o not in recent] or options
    name = random.Random(seed).choice(fresh)
    return name, tracks[name]


# --------------------------------------------------------------------------- 5. YOUTUBE SHORTS (semi-automatic)
def youtube_short(cfg, snap, post, fmt, stem, caption_body, tags):
    """Prepare a YouTube Short and open a GitHub issue so the owner gets notified to upload it."""
    yt = cfg.get("youtube_shorts") or {}
    video = POSTS / f"{stem}.mp4"
    if not video.exists():
        name, track = (post.get("_music"), post.get("_music_path")) if post.get("_music_path") \
            else pick_music(cfg, post["post_type"], stem)
        design.reel(cfg, snap, post, video, audio=track, track_name=name)
    url = host_files(cfg, [video])[0]
    title = f"{post['headline']} | F1 stats #Shorts"[:100]
    yt_tags = ", ".join(t for t in post["hashtags"][:12])
    description = (caption_body.strip() + "\n\n" + f"More F1 data every day on Instagram: {cfg['handle']}"
                   + "\n\n" + " ".join("#" + t for t in post["hashtags"][:8]))
    owner = yt.get("notify", "")
    body = f"""{('@' + owner + ' ') if owner else ''}A new YouTube Short is ready to upload.

### 1. Download the video
**[⬇️ Download the Short]({url})** (on your phone: open the link → ⋮ / Share → Download or Save video)

### 2. Upload it
YouTube app → **+** → **Short** → pick the video from your gallery → **Next**

### 3. Copy this title
```
{title}
```

### 4. Copy this description
```
{description}
```

**Tags** (YouTube Studio → Details → Show more → Tags):
```
{yt_tags}
```

Then close this issue ✅
"""
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        log("YouTube Short ready (no GitHub token to open an issue): " + url)
        return
    r = requests.post(f"https://api.github.com/repos/{repo}/issues", timeout=30,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"title": f"🎬 YouTube Short ready: {post['headline']}", "body": body,
                            "labels": ["youtube-short"]})
    if not r.ok:
        raise RuntimeError(f"Could not open the GitHub issue: {r.status_code} {r.text[:200]}")
    log(f"YouTube Short issue opened: {r.json().get('html_url')}")


def diagnose(cfg):
    """Read-only checks that show which part of Meta's access is failing. Never posts."""
    base = f"https://{cfg['graph_api_host']}/{cfg['graph_api_version']}"
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    uid = os.environ.get("IG_USER_ID", "").strip()
    print(f"Token present: {bool(token)} (length {len(token)}), starts with: {token[:4]}...")
    print(f"IG_USER_ID: {uid or '(not set)'}\n")
    checks = [("Who does the token belong to", "me", {"fields": "id,name"}),
              ("Instagram accounts the token can use", "me/assigned_instagram_accounts", {}),
              ("Read the Instagram account", uid, {"fields": "id,username"}),
              ("Publishing quota (needs publish permission)", f"{uid}/content_publishing_limit",
               {"fields": "quota_usage,config"})]
    for label, path, params in checks:
        if not path:
            continue
        try:
            r = requests.get(f"{base}/{path}", params={**params, "access_token": token}, timeout=30)
            body = r.text[:400]
        except Exception as e:
            body = str(e).replace(token, "***") if token else str(e)
            r = None
        ok = "OK  " if r is not None and r.ok else "FAIL"
        print(f"[{ok}] {label}\n       {body}\n")
    print("Read-only check finished: nothing was posted.")


# --------------------------------------------------------------------------- MAIN
def news_due(cfg, snap, history, now, force=False):
    """One news post a day, between race weekends (not when the next race is 2 days or less away)."""
    n = cfg.get("news") or {}
    if not n.get("enabled"):
        return False, "news posts are off"
    today = now.date().isoformat()
    if any(h["date"] == today and h.get("post_type") == "news" for h in history):
        return False, "today's news post is done"
    if not force and now.hour < n.get("post_hour", 13):
        return False, f"news post waits for {n.get('post_hour', 13)}:00"
    nx = snap.get("next_race")
    if nx and nx["days_to_race"] <= 2:
        return False, "race weekend: results take priority"
    if snap.get("days_since_last_race") == 0:
        return False, "race day"
    return True, ""


def find_story(cfg, snap, history):
    """Fetch the feeds, pick a verified story about a current driver/team, add our numbers."""
    n = cfg.get("news") or {}
    items, failed = news.fetch(n.get("feeds") or None, hours=n.get("lookback_hours", 36))
    if failed:
        log(f"News feeds unavailable this run: {', '.join(failed)}")
    drivers = [r for r in snap["season_stats"] if r.get("driver_id")]
    teams = snap["constructor_standings"]
    cands = news.stories(items, drivers, teams)
    log(f"News: {len(items)} headlines, {len(cands)} candidate stories")
    st = news.pick(cands, history, n.get("min_sources", 2))
    if not st:
        return None
    kind, ent = st["subject"]
    season, done = snap["season"], snap.get("rounds_remaining", 1) == 0
    if kind == "driver":
        row = next(r for r in drivers if r["driver_id"] == ent)
        car = f1data.driver_career(ent, season, done)
        stand = next((s for s in snap["driver_standings"] if s["name"] == row["name"]), None)
        st.update(name=row["name"], team_id=row["team_id"])
        season_tiles = [("Championship", f"P{stand['pos']}" if stand else "-"),
                        ("Points", design._n(stand["points"]) if stand else "-"),
                        ("Wins", row["wins"]), ("Podiums", row["podiums"]), ("Poles", row["poles"]),
                        ("Avg finish", row["avg_finish"])]
        st["season_line"] = (f"P{stand['pos']} in the championship with {design._n(stand['points'])} points, "
                             f"{row['wins']} wins and {row['podiums']} podiums" if stand else "")
    else:
        row = next(t for t in teams if t["team_id"] == ent)
        car = f1data.constructor_career(ent, season, done)
        st.update(name=row["team"], team_id=ent)
        season_tiles = [("Championship", f"P{row['pos']}"), ("Points", design._n(row["points"])),
                        ("Wins", row["wins"]), ("Gap to leader", design._n(row.get("gap_to_leader", 0)))]
        st["season_line"] = f"P{row['pos']} in the constructors' championship with {design._n(row['points'])} points"
    st["kind"] = kind
    st["career"] = car
    st["quote"] = news.quote(st["title"])
    st["career_tiles"] = [("Career starts", car["starts"]), ("Career wins", car["wins"]),
                          ("Podiums", car["podiums"]), ("Starts from pole", car["poles"]),
                          ("Championships", len(car["titles"])), ("Seasons", car["seasons"])]
    st["season_tiles"] = season_tiles
    return st


def career_board(snap, history):
    """All-time leaderboard of the current grid for the next metric in rotation."""
    used = [h.get("metric") for h in history if h.get("post_type") == "career_leaderboard"]
    metrics = list(f1data.CAREER_METRICS)
    metric = next((m for m in metrics if m not in used[-(len(metrics) - 1):]), metrics[0])
    done = snap.get("rounds_remaining", 1) == 0
    rows = []
    for r in snap["season_stats"]:
        v = f1data.career_metric(r["driver_id"], metric, snap["season"], done)
        rows.append({"name": r["name"], "team": r["team"], "team_id": r["team_id"], "value": v})
    rows.sort(key=lambda r: (-r["value"], r["name"]))
    label = f1data.CAREER_METRICS[metric]
    short = {"wins": "wins", "podiums": "podiums", "poles": "poles", "starts": "starts", "titles": "titles"}[metric]
    return {"metric": metric, "label": label, "short": short, "rows": rows[:10]}


def history_entry(snap, post, now, kind, fmt, media_id, link):
    pt = post["post_type"]
    round_for = {"race_result": (snap["last_race"] or {}).get("round"),
                 "result_update": (snap["last_race"] or {}).get("round"),
                 "race_preview": (snap["next_race"] or {}).get("round"),
                 "qualifying_result": (snap.get("latest_qualifying") or {}).get("round"),
                 "sprint_result": (snap.get("latest_sprint") or {}).get("round")}
    season_for = int(snap["next_race"]["season"]) if pt == "race_preview" else snap["season"]
    entry = {"date": now.date().isoformat(), "time": f"{now:%H:%M}", "kind": kind, "post_type": pt,
             "format": fmt, "metric": post.get("metric"), "season": season_for,
             "round": round_for.get(pt, snap["round"]), "headline": post["headline"],
             "music": post.get("_music"), "media_id": media_id, "permalink": link}
    if post.get("_subject"):
        entry["subject"] = post["_subject"]
    if pt == "career_leaderboard" and post.get("_board"):
        entry["metric"] = post["_board"]["metric"]
    if pt == "news" and post.get("_story"):
        entry.update(story_title=post["_story"]["title"], story_tokens=post["_story"]["tokens"],
                     sources=post["_story"]["sources"])
    if pt in ("race_result", "result_update") and snap.get("last_race"):
        entry["fingerprint"] = fingerprint(snap["last_race"]["results"])
    if post.get("_scene"):
        entry["scene"] = post["_scene"]  # which 3D subject filmed it (for the Insights loop)
    return entry


def post_queue(cfg, history, now, args):
    """Post the oldest ready-made Reel in queue/<name>/ (reel.mp4, caption.txt, meta.json, cover.jpg).
    Used for hand-made Reels. One per run. Returns True if it handled an item."""
    ready = []
    for m in sorted((ROOT / "queue").glob("*/meta.json")):
        meta = json.loads(m.read_text())
        at = meta.get("post_at")  # optional local time, e.g. "2026-12-14T20:00"
        if at and now < dt.datetime.fromisoformat(at).replace(tzinfo=now.tzinfo):
            log(f"Queued Reel {m.parent.name} waits until {at}")
            continue
        ready.append((m.parent, meta))
    if not ready:
        return False
    d, meta = ready[0]
    if meta.get("build") == "explained" and not (d / "script.json").exists():
        # research this week's headlines and build the F1 Explained Reel here, on the runner
        post = explained.build(cfg, history, now, meta.get("topic"))
        r = post["_research"]
        log(f"F1 Explained: researched headlines -> '{r['topic']}' ({r['headline_matches']} matches; {r['headline'] or 'no headline'})")
        (d / "script.json").write_text(json.dumps(post["_script"], indent=2, ensure_ascii=False))
        (d / "caption.txt").write_text(post["caption"] + "\n\n" + " ".join("#" + t for t in post["hashtags"]))
        meta.update(post_type="explained", headline=post["headline"], scene=post["scene"],
                    scene_text=post.get("scene_text"), scene_colours=post.get("scene_colours"), subject=post["_subject"])
    caption = (d / "caption.txt").read_text().strip()[:2200]
    log(f"Queued Reel found: {d.name} | {meta.get('headline', '')}")
    video, cover = d / "reel.mp4", d / "cover.jpg"
    rendered_cover = False
    if not video.exists() and (d / "script.json").exists():  # a script to film: render it in Blender now
        log("Rendering the queued script (Blender + voiceover)...")
        if args.dry_run:
            return True
        try:
            import reel3d
            name, track = pick_music(cfg, meta.get("post_type", "news"), d.name, history)
            import copy
            light = copy.deepcopy(cfg)
            light["reel_3d"].update(resolution_percent=50, samples=6)
            for i, c in enumerate((cfg, light)):  # second try with lighter settings
                try:
                    reel3d.render(c, None, {"post_type": meta.get("post_type", "news"), "headline": meta.get("headline", d.name),
                                            "accent": meta.get("accent"), "scene": meta.get("scene"),
                                            "scene_text": meta.get("scene_text"), "scene_colours": meta.get("scene_colours")},
                                  video, audio=track, track_name=name,
                                  script=json.loads((d / "script.json").read_text()))
                    break
                except Exception:  # noqa: BLE001
                    if i == 1:
                        raise
            meta["music"] = name
            if not cover.exists():
                cover, rendered_cover = d / "reel-cover.jpg", True
        except Exception as e:  # noqa: BLE001
            log(f"Queued script failed to render ({str(e)[:300]}); posting the normal Reel instead")
            (d / "meta.json").rename(d / "meta.failed.json")  # don't retry every run
            return False
    if meta.get("cover_download") and not (d / "cover.jpg").exists():  # e.g. a Canva export link
        try:
            r = requests.get(meta["cover_download"], timeout=60)
            r.raise_for_status()
            (d / "cover.jpg").write_bytes(r.content)
            cover, rendered_cover = d / "cover.jpg", True
            log("Downloaded the cover (Canva export)")
        except Exception as e:  # noqa: BLE001
            log(f"Cover download failed ({e}); using the Reel's own cover")
    if args.dry_run:
        return True
    ig = Instagram(cfg)
    dup = ig.already_posted(caption)
    if dup:
        media_id, link = dup.get("id"), dup.get("permalink")
        log(f"Already on Instagram ({link}); recording it")
    else:
        cover_url = None
        if rendered_cover:
            try:
                cover_url = host_files(cfg, [cover])[0]
                for _ in range(12):  # a just-pushed file takes a moment to appear; Instagram fails if it can't fetch it
                    if requests.head(cover_url, timeout=15).status_code == 200:
                        break
                    time.sleep(10)
            except Exception as e:  # noqa: BLE001
                log(f"Cover upload skipped: {e}")
        elif cover.exists() and os.environ.get("GITHUB_REPOSITORY"):  # already committed: serve it straight from the repo
            cover_url = (f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/"
                         f"{os.environ.get('GITHUB_REF_NAME', 'main')}/{cover.relative_to(ROOT).as_posix()}")
        thumb_ms = None
        if cover.exists() and not meta.get("no_end_card"):
            # Instagram sometimes ignores cover_url, so the cover is also added as a 1-second end card and the
            # Reel's cover is pointed at that frame. That way the right cover shows either way.
            try:
                carded = d / "reel-carded.mp4"
                dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                            str(video)], capture_output=True, text=True, check=True).stdout.strip())
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-loop", "1", "-t", "1", "-i", str(cover),
                                "-f", "lavfi", "-t", "1", "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex",
                                "[1:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p[c];"
                                "[0:v]fps=30,format=yuv420p,setsar=1[v];[v][0:a][c][2:a]concat=n=2:v=1:a=1[ov][oa]",
                                "-map", "[ov]", "-map", "[oa]", "-c:v", "libx264", "-crf", "19", "-preset", "veryfast",
                                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(carded)],
                               check=True)
                video, thumb_ms = carded, int((dur + 0.5) * 1000)
                cover_url = None  # use the end-card frame as the cover
                log("Added the cover as a 1 s end card; Reel cover set to that frame")
            except Exception as e:  # noqa: BLE001
                log(f"End-card cover skipped ({e})")
        media_id, link = ig.reel(video, caption, cover_url, audio_name=meta.get("audio_name", "F1 Databox - Original"),
                                 thumb_offset_ms=thumb_ms, trial=False)  # the user's own scripts go to everyone
    entry = {"date": now.date().isoformat(), "time": f"{now:%H:%M}", "kind": meta.get("kind", "queued"),
             "post_type": meta.get("post_type", "news"), "format": "reel", "metric": None,
             "season": meta.get("season"), "round": meta.get("round"), "headline": meta.get("headline", d.name),
             "music": meta.get("music"), "media_id": media_id, "permalink": link}
    if meta.get("subject"):
        entry["subject"] = meta["subject"]
    entry["scene"] = meta.get("scene")
    entry["made_by"] = meta.get("made_by") or ("agent" if meta.get("build") == "explained" else "user script")
    entry["by_user"] = entry["made_by"] == "user script"
    if meta.get("story_title"):
        entry.update(story_title=meta["story_title"], story_tokens=sorted(news._tokens(meta["story_title"])))
    history.append(entry)
    HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False))
    POSTS.mkdir(exist_ok=True)
    shutil.move(str(d), str(POSTS / f"{now:%Y-%m-%d-%H%M}-queued-{d.name}"))
    log(f"Published queued Reel! {link}")
    return True


def maintenance(cfg, history, state, state_file, snap, now, args):
    """Once a day: Instagram connection check (alert issue if broken), old-media cleanup,
    and on Mondays the weekly health report. Never blocks posting."""
    if args.dry_run or state.get("maintenance_day") == now.date().isoformat():
        return
    try:
        state["maintenance_day"] = now.date().isoformat()
        state_file.write_text(json.dumps(state, indent=2))
        notify = (cfg.get("youtube_shorts") or {}).get("notify", "")
        ok, detail = health.token_check(cfg)
        title = "⚠️ Instagram connection problem"
        if ok:
            health.close_issue(title, "Daily check: Instagram connection is OK again ✅")
        else:
            health.open_issue_once(title, (
                "The daily read-only check could not reach your Instagram account, so posts will fail.\n\n"
                f"Instagram said: `{detail}`\n\n**Fix:** regenerate the token on the Meta *Unified login* page "
                "(Generate token → **Continue with Instagram**), update the `IG_ACCESS_TOKEN` secret, then run the "
                "workflow with **Only check the Instagram connection**. This issue closes itself once the check passes."),
                mention=notify)
        removed = health.cleanup_media(cfg.get("keep_media_days", 30))
        if removed:
            log(f"Cleanup: removed {removed} old media files")
        if now.weekday() == 0:
            health.weekly_report(cfg, history, snap, ok, detail, removed, now)
            log("Weekly health report opened")
    except Exception as e:  # noqa: BLE001
        log(f"Maintenance skipped: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="ignore the daily time/limit checks")
    ap.add_argument("--diagnose", action="store_true", help="check the Instagram token/app without posting")
    args = ap.parse_args()
    if args.diagnose:
        return diagnose(yaml.safe_load((ROOT / "config.yaml").read_text()))

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    design.apply_theme(cfg.get("theme", "classic"))
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    now = dt.datetime.now(ZoneInfo(cfg["display_timezone"]))

    state_file = ROOT / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if state.get("paused_until") and not args.force and dt.datetime.fromisoformat(state["paused_until"]) > now:
        log(f"Paused until {state['paused_until']} after Instagram error: {state.get('reason', '')[:160]}")
        return

    if not args.dry_run and insights.due(now):  # learn what works: every 12 hours, never blocks posting
        try:
            data = insights.collect(cfg, history, now, Instagram(cfg), log)
            if data.get("error"):
                health.open_issue_once("📊 Insights need a permission", (
                    "The agent can't read Reel insights yet, so it can't learn which Reels work.\n\n"
                    "The access token needs the **instagram_business_manage_insights** permission "
                    "(Meta app → Instagram API → permissions), then a new token in the `IG_ACCESS_TOKEN` secret.\n\n"
                    f"Error: `{data['error'][:300]}`"))
            else:
                health.close_issue("📊 Insights need a permission", "Insights are being collected ✅")
        except Exception as e:  # noqa: BLE001
            log(f"Insights skipped: {str(e)[:200]}")
    if post_queue(cfg, history, now, args):
        return
    if cfg.get("auto_posts", True) is False:  # script-only mode: the user sends a script, it's queued, the agent films it
        log("Script-only mode (auto_posts: false): nothing queued, so nothing to post.")
        return

    log("Fetching live F1 data...")
    try:
        snap = f1data.snapshot(now.date())
    except Exception as e:  # data feed down: don't fail the run every 15 minutes, alert after 6 hours
        since = state.setdefault("data_outage_since", now.isoformat(timespec="minutes"))
        state_file.write_text(json.dumps(state, indent=2))
        hours = (now - dt.datetime.fromisoformat(since)).total_seconds() / 3600
        log(f"F1 data feed unavailable ({type(e).__name__}: {str(e)[:160]}); down for {hours:.1f} h")
        if hours >= 6 and not args.dry_run:
            health.open_issue_once("⚠️ F1 data feed unavailable",
                                   f"The Jolpica-F1 data API has been unreachable since {since}. Posts are paused "
                                   "until it's back; nothing to do on your side. This issue closes itself when it recovers.",
                                   mention=(cfg.get("youtube_shorts") or {}).get("notify", ""))
        maintenance(cfg, history, state, state_file, None, now, args)
        return
    if state.pop("data_outage_since", None):
        state_file.write_text(json.dumps(state, indent=2))
        if not args.dry_run:
            health.close_issue("⚠️ F1 data feed unavailable", "Data feed is back ✅")
    maintenance(cfg, history, state, state_file, snap, now, args)
    types, reason, kind = plan(cfg, snap, history, now, args.force)
    story = None
    if kind != "event":
        due, why = news_due(cfg, snap, history, now, args.force)
        if cfg.get("auto_posts") == "fill_in":  # fill-in mode: no extra news slot, only the daily post
            due = False
        if due:
            try:
                story = find_story(cfg, snap, history)
            except Exception as e:  # noqa: BLE001 - news is a bonus; never block the daily post
                log(f"News lookup failed: {e}")
            if story:
                types, reason, kind = ["news"], f"verified story: {story['title']} ({', '.join(story['sources'])})", "news"
            else:
                log("No verified F1 story to post right now")
        elif why:
            log(why)
    log(f"Season {snap['season']} round {snap['round']} | {reason} | options: {types}")
    if not types:
        return

    otd = None
    if "on_this_day" in types:
        try:
            otd = f1data.on_this_day(now.date())
        except Exception as e:
            log(f"On-this-day lookup failed: {e}")
        if not otd:
            types.remove("on_this_day")

    if not types:
        types = ["stat_spotlight"]
    explained_post = None
    if kind == "daily" and explained.due(cfg, history, now):  # weekly "F1 Explained" Reel takes the daily slot
        try:
            explained_post = explained.build(cfg, history, now)
            r = explained_post["_research"]
            log(f"F1 Explained: researched this week's headlines -> topic '{r['topic']}' "
                f"({r['headline_matches']} matching headlines; latest: {r['headline'] or 'none'})")
            types = ["explained"]
        except Exception as e:  # noqa: BLE001
            log(f"F1 Explained failed ({e}); making the normal daily post")
    if kind == "daily" and not explained_post:
        while True:  # pick the post type, then fetch any extra data it needs
            chosen = insights.choose_weighted(types, history, now.date().isoformat()) or writer.choose(types, history)
            if chosen != "career_leaderboard":
                break
            try:
                snap["_career_board"] = career_board(snap, history)
                break
            except Exception as e:  # noqa: BLE001
                log(f"Career leaderboard data failed ({e}); choosing another post")
                types = [t for t in types if t != "career_leaderboard"] or ["stat_spotlight"]
        types = [chosen]

    post = explained_post
    use_claude = cfg.get("writer", "auto") == "claude" or \
        (cfg.get("writer", "auto") == "auto" and os.environ.get("ANTHROPIC_API_KEY"))
    if not post and use_claude and set(types) <= CLAUDE_TYPES:
        try:
            post = write_post(cfg, snap, history, types, reason)
            extra = writer.write(cfg, snap, history, [post["post_type"]], unused_metrics(history))
            post = {**extra, **post}  # keep Claude's words, add share line / hooks
        except Exception as e:
            log(f"Claude writer failed ({e}); using the free built-in writer instead")
            post = None
    if not post:
        post = writer.write(cfg, snap, history, types, unused_metrics(history), otd, story)
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in post["hashtags"][:min(5, cfg.get("hashtags_per_post", 5))])
    caption = (post["caption"].strip() + "\n.\n.\n" + tags)[:2200]
    fmt = cfg.get("formats", {}).get(post["post_type"], "image")
    log(f"Decided: {post['post_type']} {post.get('metric') or ''} as {fmt} | {post['headline']}")

    POSTS.mkdir(exist_ok=True)
    stem = f"{now:%Y-%m-%d-%H%M}-{post['post_type']}"
    (POSTS / f"{stem}.json").write_text(json.dumps({k: v for k, v in post.items() if not k.startswith("_")}
                                                   | {"full_caption": caption, "format": fmt}, indent=2, ensure_ascii=False))

    # Build media for the chosen format, falling back to simpler formats if anything fails
    attempts = {"reel": ["reel", "carousel", "image"], "carousel": ["carousel", "image"]}.get(fmt, ["image"])
    r3 = cfg.get("reel_3d") or {}
    if r3.get("enabled") and r3.get("always", True):
        attempts = ["reel"]  # Blender Reels only: if rendering fails, skip this run and retry on the next one
    ig = None if args.dry_run else Instagram(cfg)
    if ig:
        dup = ig.already_posted(post["caption"])
        if dup:  # e.g. a previous run posted it but couldn't save history: record it, don't post twice
            log(f"Already on Instagram ({dup.get('permalink')}); recording it instead of posting again")
            history.append(history_entry(snap, post, now, kind, "existing", dup.get("id"), dup.get("permalink")))
            HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False))
            return
    media_id = link = None
    for f in attempts:
        try:
            if f == "reel":
                video = POSTS / f"{stem}.mp4"
                track_name, track = pick_music(cfg, post["post_type"], stem, history)
                post["_music"], post["_music_path"] = track_name, track
                design.reel(cfg, snap, post, video, audio=track, track_name=track_name)
                log(f"Reel rendered: {video} (music: {track_name or 'none'})")
                if args.dry_run:
                    break
                cover_url = host_files(cfg, [POSTS / f"{stem}-cover.jpg"])[0]
                audio_label = {"race": "Lights Out", "v10": "V10 Scream", "hype": "Full Throttle", "tense": "Final Lap",
                               "epic": "Grand Prix", "chill": "Cool Down Lap"}.get(track_name or "", "Original")
                media_id, link = ig.reel(video, caption, cover_url, audio_name=f"F1 Databox - {audio_label}")
            elif f == "carousel":
                slides = design.carousel(cfg, snap, post, POSTS, stem)
                log(f"Carousel rendered: {len(slides)} slides")
                if args.dry_run:
                    break
                media_id, link = ig.carousel(host_files(cfg, slides), caption)
            else:
                img = POSTS / f"{stem}.jpg"
                design.render(cfg, snap, post, img)
                if args.dry_run:
                    break
                media_id, link = ig.image(host_files(cfg, [img])[0], caption)
            fmt = f
            break
        except Exception as e:
            log(f"{f} failed: {e}")
            msg = str(e)
            blocked = any(k in msg for k in ('"code":190', '"code":200', '"code":10,', "API access blocked",
                                             "Error validating access token"))
            if blocked and not args.dry_run:
                # Account/token problem: other formats won't help, and hammering the API can make blocks worse.
                hours = cfg.get("pause_hours_after_block", 3)
                until = (now + dt.timedelta(hours=hours)).isoformat(timespec="minutes")
                state_file.write_text(json.dumps({"paused_until": until, "reason": msg[:300]}, indent=2))
                log(f"Instagram refused access; pausing posts until {until}. Fix the token/app, then run with 'Post now'.")
                health.open_issue_once("⚠️ Instagram connection problem", (
                    f"Instagram refused a post and posting is paused until {until}.\n\nInstagram said: `{msg[:300]}`\n\n"
                    "**Fix:** regenerate the token on the Meta *Unified login* page (Generate token → **Continue with "
                    "Instagram**), update the `IG_ACCESS_TOKEN` secret, then run the workflow with **Post now**."),
                    mention=(cfg.get("youtube_shorts") or {}).get("notify", ""))
                raise
            if f == attempts[-1]:
                if "Blender Reel failed" in msg and not args.dry_run:
                    health.open_issue_once("⚠️ Blender Reel failed to render", (
                        f"The agent couldn't render today's {post['post_type']} Reel in Blender, so nothing was posted. "
                        f"It retries on every run.\n\nError: `{msg[:400]}`"))
                raise
    if args.dry_run:
        log(f"Dry run complete.\n\n{caption}")
        return

    history.append(history_entry(snap, post, now, kind, fmt, media_id, link))
    HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False))
    if state.pop("paused_until", None):
        state.pop("reason", None)
        state_file.write_text(json.dumps(state, indent=2))
    log(f"Published {fmt}! {link}")

    if (cfg.get("youtube_shorts") or {}).get("enabled") and \
            post["post_type"] in (cfg["youtube_shorts"].get("post_types") or [post["post_type"]]):
        try:
            youtube_short(cfg, snap, post, fmt, stem, post["caption"], post["hashtags"])
        except Exception as e:  # never let YouTube prep break the Instagram run
            log(f"YouTube Short prep failed: {e}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"FAILED: {e}")
        sys.exit(1)
