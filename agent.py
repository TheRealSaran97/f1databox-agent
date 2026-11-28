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

import requests
import yaml

import design
import f1data
import writer

ROOT = Path(__file__).parent
POSTS = ROOT / "posts"
HISTORY = ROOT / "history.json"
METRICS = list(design.METRIC_LABELS)


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# --------------------------------------------------------------------------- 1. DECIDE
def candidates(snap, history):
    """Return (post types allowed today, reason). Time-critical posts take priority."""
    season, rnd = snap["season"], snap["round"]
    done = {(h["post_type"], h.get("season"), h.get("round")) for h in history}
    lr, nx = snap["last_race"], snap["next_race"]

    if lr and snap["days_since_last_race"] is not None and snap["days_since_last_race"] <= 2 \
            and ("race_result", season, lr["round"]) not in done:
        return ["race_result"], f"{lr['race']} finished {snap['days_since_last_race']} day(s) ago"
    if nx and 0 <= nx["days_to_race"] <= 3 and ("race_preview", int(nx["season"]), nx["round"]) not in done:
        return ["race_preview"], f"{nx['race']} is in {nx['days_to_race']} day(s)"

    recent_types = [h["post_type"] for h in history[-3:]]
    pool = []
    for t in ("driver_standings", "constructor_standings", "head_to_head"):
        if (t, season, rnd) not in done and t not in recent_types:
            pool.append(t)
    if not snap["teammate_quali_h2h"] and "head_to_head" in pool:
        pool.remove("head_to_head")
    pool.append("stat_spotlight")  # always available
    return pool, "regular day: choose the most interesting angle"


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


# --------------------------------------------------------------------------- 3. HOST + 4. PUBLISH
def host_image(cfg, path):
    if cfg["image_host"] == "imgbb":
        r = requests.post("https://api.imgbb.com/1/upload",
                          data={"key": os.environ["IMGBB_API_KEY"],
                                "image": base64.b64encode(path.read_bytes()).decode()}, timeout=60)
        r.raise_for_status()
        return r.json()["data"]["url"]
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    rel = path.relative_to(ROOT).as_posix()
    for cmd in (["git", "add", rel], ["git", "commit", "-m", f"Add image {path.name}"], ["git", "push"]):
        subprocess.run(cmd, cwd=ROOT, check=True)
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}"
    for _ in range(12):
        if requests.head(url, timeout=20).status_code == 200:
            return url
        time.sleep(5)
    raise RuntimeError(f"Image never became reachable at {url} (is the repo public?)")


def publish(cfg, image_url, caption):
    base = f"https://{cfg['graph_api_host']}/{cfg['graph_api_version']}"
    token = os.environ["IG_ACCESS_TOKEN"]

    def call(method, url, **params):
        params["access_token"] = token
        r = requests.request(method, url, params=params if method == "GET" else None,
                             data=params if method == "POST" else None, timeout=60)
        if not r.ok:
            raise RuntimeError(f"Instagram API error {r.status_code}: {r.text}")
        return r.json()

    uid = os.environ.get("IG_USER_ID", "").strip()
    if not uid:  # Unified login tokens: discover the Instagram account shared with the app
        accounts = call("GET", f"{base}/me/assigned_instagram_accounts").get("data", [])
        if not accounts:
            raise RuntimeError("Token has no Instagram account assigned. Re-generate it for @f1.databox.")
        wanted = cfg["handle"].lstrip("@").lower()
        match = [a for a in accounts if str(a.get("username", "")).lower() == wanted]
        uid = (match or accounts)[0]["id"]
        log(f"Using Instagram account id {uid}")
    container = call("POST", f"{base}/{uid}/media", image_url=image_url, caption=caption)["id"]
    for _ in range(30):
        status = call("GET", f"{base}/{container}", fields="status_code").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Container failed: {status}")
        time.sleep(5)
    media_id = call("POST", f"{base}/{uid}/media_publish", creation_id=container)["id"]
    link = call("GET", f"{base}/{media_id}", fields="permalink").get("permalink", "")
    return media_id, link


# --------------------------------------------------------------------------- MAIN
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    today = dt.date.today().isoformat()
    if not args.dry_run and any(h["date"] == today and h.get("media_id") for h in history):
        log("Already posted today, nothing to do.")
        return

    log("Fetching live F1 data...")
    snap = f1data.snapshot()
    types, reason = candidates(snap, history)
    log(f"Season {snap['season']} round {snap['round']} | options: {types} ({reason})")

    use_claude = cfg.get("writer", "auto") == "claude" or \
        (cfg.get("writer", "auto") == "auto" and os.environ.get("ANTHROPIC_API_KEY"))
    post = None
    if use_claude:
        try:
            post = write_post(cfg, snap, history, types, reason)
        except Exception as e:
            log(f"Claude writer failed ({e}); using the free built-in writer instead")
    if not post:
        post = writer.write(cfg, snap, history, types, unused_metrics(history))
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in post["hashtags"][:30])
    caption = (post["caption"].strip() + "\n.\n.\n" + tags)[:2200]
    log(f"Decided: {post['post_type']} {post.get('metric', '')} | {post['headline']}")

    POSTS.mkdir(exist_ok=True)
    img = POSTS / f"{today}.jpg"
    design.render(cfg, snap, post, img)
    (POSTS / f"{today}.json").write_text(json.dumps({**post, "full_caption": caption}, indent=2, ensure_ascii=False))

    round_for = {"race_result": snap["last_race"]["round"] if snap["last_race"] else None,
                 "race_preview": snap["next_race"]["round"] if snap["next_race"] else None}
    season_for = int(snap["next_race"]["season"]) if post["post_type"] == "race_preview" else snap["season"]
    entry = {"date": today, "post_type": post["post_type"], "metric": post.get("metric"),
             "season": season_for, "round": round_for.get(post["post_type"], snap["round"]),
             "headline": post["headline"]}
    if args.dry_run:
        log(f"Dry run, saved {img}\n\n{caption}")
        return
    url = host_image(cfg, img)
    media_id, link = publish(cfg, url, caption)
    entry.update(media_id=media_id, permalink=link)
    history.append(entry)
    HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False))
    log(f"Published! {link}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"FAILED: {e}")
        sys.exit(1)
