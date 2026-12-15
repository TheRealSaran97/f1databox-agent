"""Builds the voiceover script for a Reel from the post the writer made (news story or the day's data).
Facts come only from the post/data: the agent never invents claims."""
import re

import design
import motion


def speakable(s):
    s = str(s)
    s = re.sub(r"[^\x00-\x7F’‘“”–]", "", s)          # drop emoji
    s = s.replace("“", "").replace("”", "").replace("’", "'").replace("‘", "'")
    s = re.sub(r"(\d)\s*[–-]\s*(\d)", r"\1 to \2", s)
    s = re.sub(r"(^|\s)-(\d)", r"\1minus \2", s)
    s = s.replace(" pts", " points").replace("·", ",").replace("F1 Databox", "F1 DataBox")
    s = re.sub(r"\bP(\d+)\b", r"P\1", s)
    return re.sub(r"\s+", " ", s).strip(" ,")


def _sent(s):
    s = speakable(s)
    return s if s.endswith((".", "?", "!")) else s + "."


# What worked on YouTube (see docs/content-playbook.md): open with ONE curious question, then the number.
HOOK_QUESTIONS = {
    "race_result": "Who won it, and by how much?",
    "result_update": "Did the result just change?",
    "qualifying_result": "Who's on pole?",
    "sprint_result": "Who took the sprint?",
    "race_preview": "Who's the favourite this weekend?",
    "driver_standings": "Who's really leading the title fight?",
    "constructor_standings": "Which team is actually on top?",
    "head_to_head": "Who really won this teammate battle?",
    "stat_spotlight": "Who leads F1 in this stat?",
    "on_this_day": "What happened on this day in F1?",
    "driver_report": "Was this season a hit or a miss?",
    "team_report": "Was this season a hit or a miss?",
    "career_leaderboard": "Who has the most on today's grid?",
    "season_countdown": "How long until F1 is back?",
}


def build(cfg, snap, post):
    """Returns {"lines": [spoken lines], "beats": [on-screen cards, one per line]}.
    Beat kinds: hook, stat (title/value/sub/colour), cta."""
    pt = post["post_type"]
    beats = []
    if pt == "news" and post.get("_story"):
        st = post["_story"]
        src = ", ".join(st.get("sources", [])[:2])
        beats.append(dict(kind="hook", say=f"{st['name']} is in the headlines. {_sent(st['quote'])}",
                          title=st["name"].upper(), quote=st["quote"], sub=f"via {src}" if src else ""))
        if st.get("season_line"):
            beats.append(dict(kind="stat", say=_sent(f"This season: {st['season_line']}"), title=f"{snap['season']} SO FAR",
                              value=dict(st["season_tiles"]).get("Championship", ""), sub=st["season_line"]))
        c = st["career"]
        beats.append(dict(kind="stat", say=_sent(f"Career: {c['starts']} starts, {c['wins']} wins and {c['podiums']} podiums"),
                          title="CAREER", value=f"{c['wins']} WINS", sub=f"{c['starts']} starts · {c['podiums']} podiums"))
    else:
        q = HOOK_QUESTIONS.get(pt, "")
        beats.append(dict(kind="hook", say=f"{q} {_sent(post['headline'])}".strip(), title=post["headline"].upper(),
                          sub=post.get("subline", "")))
        data = motion.rows_for(cfg, snap, post)
        hero, rows = data.get("hero"), [r for r in data["rows"] if not r.get("section")]
        if hero:
            name = f"{hero.get('first', '')} {hero.get('last', '')}".strip()
            val = design._n(hero["num"]) if hero.get("num") is not None else hero.get("text", "")
            beats.append(dict(kind="stat", say=_sent(f"{name + ': ' if name else ''}{val} {hero.get('label', '')}"),
                              title=(name or hero.get("label", "")).upper(), value=str(val),
                              sub=hero.get("label", "") if name else hero.get("sub", ""), colour=hero.get("colour")))
        for r in rows[: 4 - len(beats)]:
            name = f"{r.get('first', '')} {r.get('last', '')}".strip()
            val = r.get("value") or (f"{design._n(r['num'])}{r.get('suffix', '')}" if r.get("num") is not None else "")
            pos = f"P{r['pos']}, " if str(r.get("pos", "")).isdigit() and int(r["pos"]) < 30 else ""
            beats.append(dict(kind="stat", say=_sent(f"{pos}{name}, {val}" if val else f"{pos}{name}"),
                              title=name.upper(), value=str(val), sub=r.get("sub", ""), colour=r.get("colour"),
                              frac=r.get("frac")))
    q = post.get("question") or "What's your take?"
    beats.append(dict(kind="cta", say=f"{_sent(q)} Follow F1 DataBox.", title=speakable(q).upper(),
                      sub=f"FOLLOW {cfg['handle'].upper()}"))
    for b in beats:
        b["say"] = speakable(b["say"])
    return {"lines": [b["say"] for b in beats], "beats": beats}
