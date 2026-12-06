"""Free, offline post writer: builds headlines, captions and hashtags straight from the data.

No AI service or API key needed. Every number comes from the live F1 data, so nothing can be made up.
"""
import random
import re

from design import METRIC_LABELS

TEAM_TAGS = {
    "mercedes": "MercedesAMGF1", "red_bull": "RedBullRacing", "ferrari": "Ferrari", "mclaren": "McLaren",
    "aston_martin": "AstonMartinF1", "alpine": "AlpineF1", "williams": "WilliamsRacing", "rb": "RacingBulls",
    "haas": "HaasF1", "sauber": "Sauber", "audi": "AudiF1", "cadillac": "CadillacF1",
}
BASE_TAGS = ["F1", "Formula1", "F1Data", "F1Stats", "SEASON", "Motorsport", "F1Fans", "F1Twitter",
             "Formula1Data", "F1Analysis", "Racing", "GrandPrix", "F1India", "F1News", "DataViz"]


def surname(name):
    return name.split()[-1]


def poss(name):
    """Possessive: Albon's, Williams'."""
    return name + ("'" if name.endswith("s") else "'s")


def short_race(race):
    return race.replace("Grand Prix", "GP")


def num(v):
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def tag(s):
    return re.sub(r"[^A-Za-z0-9]", "", s)


def hashtags(cfg, extra, season):
    """Instagram allows at most 5 hashtags (Dec 2025) and suppresses posts with more.
    Use: #F1 + the 2 most specific tags (race / driver / team) + #F1Stats + #F1<season>."""
    def norm(x):
        x = tag(x).replace("GrandPrix", "GP")
        return x
    specific = []
    for x in extra:
        t = norm(x)
        low = t.lower()
        if t and low not in {s.lower() for s in specific} and low not in ("f1", f"f1{season}") \
                and not low.startswith("f1stats"):
            specific.append(t)
    tags, seen = [], set()
    for t in ["F1"] + specific[:2] + ["F1Stats", f"F1{season}"]:
        if t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    return tags[:min(5, cfg.get("hashtags_per_post", 5))]


def pick(rng, options):
    return rng.choice(options)


# --------------------------------------------------------------------------- per post type
def race_result(snap, rng):
    lr = snap["last_race"]
    res = lr["results"]
    w, p2, p3 = res[0], res[1], res[2]
    race = short_race(lr["race"])
    movers = [r for r in res[:10] if r["grid"] and r["grid"] - r["pos"] > 0]
    mover = max(movers, key=lambda r: r["grid"] - r["pos"]) if movers else None
    fl = next((r for r in res if r["fastest_lap"]), None)
    gap = p2["time"] if p2["time"].startswith("+") else None

    headline = pick(rng, [f"{surname(w['name'])} wins the {race}",
                          f"{surname(w['name'])} takes {race} victory",
                          f"{race}: {surname(w['name'])} on top"])
    sub = f"{gap.lstrip('+')}s clear of {surname(p2['name'])}" if gap else f"Ahead of {surname(p2['name'])} and {surname(p3['name'])}"
    if w["grid"]:
        sub += f" · started P{w['grid']}"
    lines = [
        f"🏁 {w['name']} wins the {lr['race']} for {w['team']}.",
        "",
        f"🥇 {w['name']}",
        f"🥈 {p2['name']}" + (f" ({p2['time']})" if gap else ""),
        f"🥉 {p3['name']}" + (f" ({p3['time']})" if p3['time'].startswith('+') else ""),
        "",
    ]
    if mover:
        lines.append(f"📈 Biggest mover in the top 10: {mover['name']}, P{mover['grid']} → P{mover['pos']} (+{mover['grid'] - mover['pos']})")
    if fl:
        lines.append(f"⚡ Fastest lap: {fl['name']}")
    lines += ["", f"Who was your driver of the day in {race}? 👇"]
    tags = [lr["race"].replace(" ", ""), surname(w["name"]), TEAM_TAGS.get(w["team_id"], w["team"]), "RaceResults"]
    return headline, sub, "\n".join(lines), tags


def race_preview(snap, rng):
    nx = snap["next_race"]
    race = short_race(nx["race"])
    days = nx["days_to_race"]
    when = "this weekend" if days <= 3 else f"in {days} days"
    headline = pick(rng, [f"{race}: race week", f"Next up: {race}", f"{nx['country']} is calling"])
    sub = f"Round {nx['round']} · {nx['circuit']}"
    lines = [f"🗓️ The {nx['race']} is {when}.", f"📍 {nx['circuit']}, {nx['locality']}", ""]
    h = nx.get("history")
    if h and h["recent_winners"]:
        last = h["recent_winners"][0]
        lines.append(f"🏆 Last winner here: {last['name']} ({last['season']}, {last['team']})")
        mw = h["most_wins"][0]
        lines.append(f"👑 Most wins at this track: {mw['name']} ({mw['wins']})")
        lines.append("")
    if snap["driver_standings"]:
        a, b = snap["driver_standings"][0], snap["driver_standings"][1]
        lines.append(f"📊 Championship: {a['name']} leads {b['name']} by {num(b['gap_to_leader'])} points.")
        lines.append("")
    lines += ["⏰ Session times (IST) are on the card. Save it!", "", f"Who's your pick to win the {race}? 👇"]
    tags = [nx["race"].replace(" ", ""), nx["country"] + "GP", "RaceWeek"]
    return headline, sub, "\n".join(lines), tags


def driver_standings(snap, rng):
    ds = snap["driver_standings"]
    a, b, c = ds[0], ds[1], ds[2]
    gap = b["gap_to_leader"]
    left = snap["rounds_remaining"]
    headline = pick(rng, [f"{surname(a['name'])} leads by {num(gap)}",
                          f"The title fight: {num(gap)} points",
                          f"{surname(a['name'])} vs {surname(b['name'])}"])
    sub = f"{left} round{'s' if left != 1 else ''} to go" if left else f"Final standings after round {snap['round']}"
    sub += f" · {num(a['points'])} pts at the top"
    lines = [f"📊 Drivers' championship after round {snap['round']}:", "",
             f"1️⃣ {a['name']}: {num(a['points'])} pts",
             f"2️⃣ {b['name']}: {num(b['points'])} pts (-{num(b['gap_to_leader'])})",
             f"3️⃣ {c['name']}: {num(c['points'])} pts (-{num(c['gap_to_leader'])})", ""]
    close = min(ds[1:10], key=lambda r: r["gap_to_car_ahead"])
    if close["gap_to_car_ahead"] <= 10:
        ahead = ds[close["pos"] - 2]
        if close["gap_to_car_ahead"] == 0:
            lines += [f"🔥 {close['name']} and {ahead['name']} are level on points in the fight for P{ahead['pos']}.", ""]
        else:
            lines += [f"🔥 Tightest gap in the top 10: {close['name']} is just {num(close['gap_to_car_ahead'])} behind {ahead['name']} for P{ahead['pos']}.", ""]
    lines.append("Who takes the title? 👇")
    tags = ["DriversChampionship", "F1Standings", surname(a["name"]), surname(b["name"])]
    return headline, sub, "\n".join(lines), tags


def constructor_standings(snap, rng):
    cs = snap["constructor_standings"]
    a = cs[0]
    battle = min(cs[1:], key=lambda r: r["gap_to_car_ahead"])
    ahead = cs[battle["pos"] - 2]
    if battle["gap_to_car_ahead"] <= 25:
        headline = pick(rng, [f"The fight for P{ahead['pos']}", f"{ahead['team']} vs {battle['team']}"])
        sub = f"{num(battle['gap_to_car_ahead'])} points between P{ahead['pos']} and P{battle['pos']}"
    else:
        headline = pick(rng, [f"{a['team']} on top", f"{a['team']} lead the way"])
        sub = f"{num(cs[1]['gap_to_leader'])} points clear of {cs[1]['team']}"
    lines = [f"🏗️ Constructors' championship after round {snap['round']}:", "",
             f"🥇 {a['team']}: {num(a['points'])} pts"] + \
            [f"P{r['pos']} {r['team']}: {num(r['points'])} pts (-{num(r['gap_to_leader'])})" for r in cs[1:5]] + \
            ["", f"🔥 Closest battle: {ahead['team']} vs {battle['team']}, separated by {num(battle['gap_to_car_ahead'])} points.",
             "", "Which team finishes the season strongest? 👇"]
    tags = ["ConstructorsChampionship", "F1Teams", TEAM_TAGS.get(a["team_id"], a["team"]),
            TEAM_TAGS.get(battle["team_id"], battle["team"])]
    return headline, sub, "\n".join(lines), tags


def head_to_head(snap, rng):
    h = snap["teammate_quali_h2h"]
    dom = max(h, key=lambda r: abs(r["a_wins"] - r["b_wins"]))
    close = min(h, key=lambda r: abs(r["a_wins"] - r["b_wins"]))
    win = lambda r: (r["a_name"], r["a_wins"], r["b_name"], r["b_wins"]) if r["a_wins"] >= r["b_wins"] \
        else (r["b_name"], r["b_wins"], r["a_name"], r["a_wins"])
    dn, dw, ln, lw = win(dom)
    headline = pick(rng, ["Who rules the garage?", "Teammate wars: qualifying", "Beat your teammate"])
    sub = f"Qualifying head-to-heads after round {snap['round']}"
    lines = ["⚔️ The first rival is always your teammate. Saturday scores so far:", ""] + \
            [f"{r['team']}: {r['a']} {r['a_wins']}–{r['b_wins']} {r['b']}" for r in h] + \
            ["", f"💪 Most one-sided: {dn} leads {ln} {dw}–{lw}."]
    cn, cw, cl, clw = win(close)
    if close is not dom:
        lines.append(f"🤏 Closest: {cn} vs {cl}, {cw}–{clw}.")
    lines += ["", "Which teammate battle surprises you most? 👇"]
    return headline, sub, "\n".join(lines), ["Qualifying", "TeammateBattle", "HeadToHead", surname(dn)]


METRIC_TAGS = {"wins": "F1Wins", "podiums": "F1Podiums", "poles": "PolePosition", "front_rows": "FrontRow",
               "points_finishes": "Consistency", "dnfs": "DNF", "fastest_laps": "FastestLap",
               "positions_gained": "Overtakes", "avg_finish": "F1Analytics"}


def qualifying_result(snap, rng):
    q = snap["latest_qualifying"]
    res = q["results"]
    p1, p2, p3 = res[0], res[1], res[2]
    race = short_race(q["race"])
    gap = p2["gap"].lstrip("+") if p2["gap"].startswith("+") else None
    headline = pick(rng, [f"Pole for {surname(p1['name'])}", f"{surname(p1['name'])} on pole in {race.replace(' GP', '')}",
                          f"{race}: {surname(p1['name'])} takes pole"])
    sub = f"{gap}s faster than {surname(p2['name'])} · {p1['time']}" if gap else f"Ahead of {surname(p2['name'])} and {surname(p3['name'])}"
    teams = {}
    for r in res[:10]:
        teams[r["team"]] = teams.get(r["team"], 0) + 1
    both = [t for t, c in teams.items() if c == 2]
    lines = [f"⏱️ {p1['name']} takes pole for the {q['race']} with a {p1['time']}.", "",
             f"P1 {p1['name']} ({p1['team']})",
             f"P2 {p2['name']}" + (f" +{gap}" if gap else ""),
             f"P3 {p3['name']}" + (f" {p3['gap']}" if p3['gap'].startswith('+') else ""), ""]
    if both:
        lines += [f"🔧 Both cars in the top 10: {', '.join(both[:3])}.", ""]
    lines.append(f"Who wins from here tomorrow? 👇")
    return headline, sub, "\n".join(lines), [q["race"].replace(" ", ""), "Qualifying", "PolePosition", surname(p1["name"])]


def sprint_result(snap, rng):
    sp = snap["latest_sprint"]
    res = sp["results"]
    w, p2, p3 = res[0], res[1], res[2]
    race = short_race(sp["race"]).replace(" GP", "")
    headline = pick(rng, [f"{surname(w['name'])} wins the {race} sprint", f"Sprint: {surname(w['name'])} on top"])
    sub = f"{surname(p2['name'])} P2 · {surname(p3['name'])} P3 · {num(w['points'])} pts for the win"
    movers = [r for r in res[:8] if r["grid"] and r["grid"] - r["pos"] > 0]
    lines = [f"⚡ {w['name']} wins the {sp['race']} sprint.", "",
             f"🥇 {w['name']}", f"🥈 {p2['name']}" + (f" ({p2['time']})" if p2['time'].startswith('+') else ""),
             f"🥉 {p3['name']}", ""]
    if movers:
        m = max(movers, key=lambda r: r["grid"] - r["pos"])
        lines += [f"📈 Best charge in the points: {m['name']}, P{m['grid']} → P{m['pos']}", ""]
    lines.append("Does this change your pick for the main race? 👇")
    return headline, sub, "\n".join(lines), [sp["race"].replace(" ", ""), "SprintRace", surname(w["name"])]


def on_this_day(snap, rng, ev):
    w, p2, p3 = ev["podium"][0], ev["podium"][1], ev["podium"][2]
    headline = pick(rng, [f"{ev['years_ago']} years ago today", f"On this day: {surname(w['name'])}"])
    sub = f"{w['name']} won the {ev['season']} {ev['race']}"
    lines = [f"📅 On this day in {ev['season']}, {w['name']} won the {ev['race']} for {w['team']}.", "",
             f"🥇 {w['name']}", f"🥈 {p2['name']}", f"🥉 {p3['name']}", "",
             f"📍 {ev['circuit']}, {ev['country']}", "",
             "Do you remember this one? 👇"]
    return headline, sub, "\n".join(lines), ["OnThisDay", "F1History", surname(w["name"]), ev["race"].replace(" ", "")]


def result_update(snap, rng):
    """Correction post when the official classification changes after we posted (e.g. penalties)."""
    lr = snap["last_race"]
    old = snap.get("_old_fp") or []
    res = lr["results"]
    new = [r.get("code") or r["name"] for r in res[:10]]
    names = {(r.get("code") or r["name"]): r["name"] for r in res}
    changes = []
    for i, c in enumerate(new):
        if c in old and old.index(c) != i:
            changes.append(f"{names.get(c, c)}: P{old.index(c) + 1} → P{i + 1}")
        elif c not in old:
            changes.append(f"{names.get(c, c)}: now P{i + 1}")
    for c in old:
        if c not in new:
            changes.append(f"{c}: out of the top 10")
    race = short_race(lr["race"])
    headline = f"{race}: result updated"
    sub = f"{len(changes)} change{'s' if len(changes) != 1 else ''} in the top 10 · official classification"
    lines = [f"🔄 The official {lr['race']} classification has changed since our result post.", ""] + \
            [f"• {c}" for c in changes[:8]] + ["", "Updated top 10 on the card.", "", "Fair call or harsh? 👇"]
    return headline, sub, "\n".join(lines), [lr["race"].replace(" ", ""), "OfficialResult", "F1Stewards"]


def seo_title(snap, ptype, metric, otd, headline):
    """First caption line = the words people type into Instagram search (it reads captions first)."""
    s = snap["season"]
    lr, nx = snap.get("last_race") or {}, snap.get("next_race") or {}
    q, sp = snap.get("latest_qualifying") or {}, snap.get("latest_sprint") or {}
    win = lambda rows: rows[0]["name"] if rows else ""
    parts = {
        "race_result": [f"F1 {lr.get('race', '')} {s}", "Race results", f"{win(lr.get('results', []))} wins"],
        "result_update": [f"F1 {lr.get('race', '')} {s}", "Updated official results"],
        "qualifying_result": [f"F1 {q.get('race', '')} {s}", "Qualifying results", f"{win(q.get('results', []))} on pole"],
        "sprint_result": [f"F1 {sp.get('race', '')} {s}", "Sprint results", f"{win(sp.get('results', []))} wins"],
        "race_preview": [f"F1 {nx.get('race', '')} {nx.get('season', s)}", "Race weekend schedule (IST)", "Past winners"],
        "driver_standings": [f"F1 {s} drivers' championship standings", f"After round {snap['round']}"],
        "constructor_standings": [f"F1 {s} constructors' championship standings", f"After round {snap['round']}"],
        "head_to_head": [f"F1 {s} teammate battles", "Qualifying head-to-head stats"],
        "stat_spotlight": [f"F1 {s} stats", f"Most {METRIC_LABELS.get(metric or 'wins', 'wins').lower()}"],
        "on_this_day": ["F1 history", f"{otd['season']} {otd['race']}" if otd else "", "On this day"],
        "driver_report": [f"F1 {s} season review", re.sub(r"'s? " + str(s) + "$", "", headline.split(": ", 1)[-1]), "Driver stats"],
        "team_report": [f"F1 {s} season review", re.sub(r"'s? " + str(s) + "$", "", headline.split(": ", 1)[-1]), "Team stats"],
        "career_leaderboard": ["F1 records", headline, "All-time stats"],
        "season_countdown": [f"F1 {nx.get('season', s)} calendar", headline, nx.get("race", "")],
        "news": ["F1 news", headline.replace(" by the numbers", "").replace(": the numbers", ""), "Career stats"],
    }.get(ptype, [f"F1 {s}", headline])
    return " · ".join(p for p in parts if p.strip())


def news(snap, rng, st):
    """'News + Numbers': quote the headline (credited), then add our own numbers."""
    c = st["career"]
    name = st["name"]
    q = st["quote"]
    src = ", ".join(st["sources"][:3])
    headline = pick(rng, [f"{name} by the numbers", f"{name}: the numbers"])
    sub = f"Career {c['first_season']}–{snap['season']}  ·  {c['starts']} starts  ·  data, not hot takes"
    titles = f"{len(c['titles'])} ({', '.join(c['titles'][-3:])}{'…' if len(c['titles']) > 3 else ''})" if c["titles"] else "0"
    lines = [f"📰 “{q}”", f"Reported by {src}.", "",
             f"📊 {name} by the numbers:",
             f"• Starts: {c['starts']} (since {c['first_season']})",
             f"• Wins: {c['wins']}  ·  Podiums: {c['podiums']}",
             f"• Starts from pole: {c['poles']}",
             f"• Championships: {titles}"]
    if st.get("season_line"):
        lines += ["", f"📅 {snap['season']} so far: {st['season_line']}"]
    lines += ["", "What's your take on this story? 👇"]
    tag = name.split()[-1] if st["kind"] == "driver" else name
    return headline, sub, "\n".join(lines), [tag, "F1News"]


def next_teaser(snap, ptype):
    """What's coming next on the page: the reason to follow, based on the race calendar."""
    import datetime as _dt
    nx = snap.get("next_race")
    if not nx:
        return "More F1 numbers every day"
    race = short_race(nx["race"])
    d = nx["days_to_race"]
    now = _dt.datetime.now(_dt.timezone.utc)
    upcoming = []
    for label, iso in nx.get("sessions", {}).items():
        try:
            when = _dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when > now and label in ("Qualifying", "Sprint", "Race"):
            upcoming.append((when, label))
    if d <= 2 and upcoming:
        label = min(upcoming)[1]
        return f"Next: {race} {label.lower()} result, minutes after the flag"
    if d <= 4 and ptype != "race_preview":
        return f"Next: {race} race-week preview"
    if ptype == "race_preview":
        return f"All weekend: {race} results the moment they're out"
    return "Tomorrow: more F1 news and numbers"


# --------------------------------------------------------------------------- off-season series
def report_queue(snap, history, kind):
    """Countdown order for the report cards: last place first, champion last."""
    season = snap["season"]
    if kind == "driver":
        order = [r["name"] for r in sorted(snap["driver_standings"], key=lambda r: -r["pos"])]
    else:
        order = [r["team_id"] for r in sorted(snap["constructor_standings"], key=lambda r: -r["pos"])]
    done = {h.get("subject") for h in history if h.get("post_type") == f"{kind}_report" and h.get("season") == season}
    return [s for s in order if s not in done], len(order)


def _h2h_for(snap, code):
    for r in snap["teammate_quali_h2h"]:
        if r["a"] == code:
            return f"{r['a_wins']}–{r['b_wins']} vs {r['b']}"
        if r["b"] == code:
            return f"{r['b_wins']}–{r['a_wins']} vs {r['a']}"
    return "–"


def driver_report(snap, rng, history):
    queue, n = report_queue(snap, history, "driver")
    name = queue[0]
    st = next(r for r in snap["driver_standings"] if r["name"] == name)
    s = next((r for r in snap["season_stats"] if r["name"] == name), {})
    k = n - len(queue) + 1
    tiles = [("Points", num(st["points"])), ("Wins", s.get("wins", 0)), ("Podiums", s.get("podiums", 0)),
             ("Poles", s.get("poles", 0)), ("Best finish", f"P{s['best_finish']}" if s.get("best_finish") else "–"),
             ("Avg finish", s.get("avg_finish", "–")), ("DNFs", s.get("dnfs", 0)),
             ("Places gained", s.get("positions_gained", 0)), ("Teammate quali", _h2h_for(snap, st["code"]))]
    headline = f"P{st['pos']}: {poss(surname(name))} {snap['season']}"
    sub = f"Report card {k} of {n}  ·  {st['team']}  ·  {num(st['points'])} pts"
    lines = [f"📋 {snap['season']} report card #{k}: {name} ({st['team']}) finished P{st['pos']} in the championship.", ""] + \
            [f"• {lab}: {val}" for lab, val in tiles] + ["", f"Grade {poss(surname(name))} season out of 10 👇"]
    nxt = None
    if len(queue) > 1:
        nst = next(r for r in snap["driver_standings"] if r["name"] == queue[1])
        nxt = f"Next report card: P{nst['pos']}"
    extra = {"_tiles": tiles, "_hero": {"text": f"P{st['pos']}", "label": f"{snap['season']} championship"},
             "_team_id": st["team_id"], "_subject": name, "_series": (k, n), "_next": nxt}
    return headline, sub, "\n".join(lines), [surname(name), TEAM_TAGS.get(st["team_id"], st["team"]), "F1SeasonReview"], extra


def team_report(snap, rng, history):
    queue, n = report_queue(snap, history, "team")
    tid = queue[0]
    t = next(r for r in snap["constructor_standings"] if r["team_id"] == tid)
    rows = [r for r in snap["season_stats"] if r["team_id"] == tid]
    k = n - len(queue) + 1
    pair = next((r for r in snap["teammate_quali_h2h"] if r["team_id"] == tid), None)
    best = min((r["best_finish"] for r in rows if r.get("best_finish")), default=None)
    tiles = [("Points", num(t["points"])), ("Wins", t["wins"]), ("Podiums", sum(r["podiums"] for r in rows)),
             ("Poles", sum(r["poles"] for r in rows)), ("Best finish", f"P{best}" if best else "–"),
             ("DNFs", sum(r["dnfs"] for r in rows)), ("Points finishes", sum(r["points_finishes"] for r in rows)),
             ("Gap to leader", num(t.get("gap_to_leader", 0))),
             ("Teammate quali", f"{pair['a']} {pair['a_wins']}–{pair['b_wins']} {pair['b']}" if pair else "–")]
    headline = f"P{t['pos']}: {poss(t['team'])} {snap['season']}"
    sub = f"Team report card {k} of {n}  ·  {num(t['points'])} pts"
    lines = [f"🏗️ {snap['season']} team report card #{k}: {t['team']} finished P{t['pos']} in the constructors' championship.", ""] + \
             [f"• {lab}: {val}" for lab, val in tiles] + ["", f"Grade {poss(t['team'])} season out of 10 👇"]
    nxt = None
    if len(queue) > 1:
        nt = next(r for r in snap["constructor_standings"] if r["team_id"] == queue[1])
        nxt = f"Next team report card: P{nt['pos']}"
    extra = {"_tiles": tiles, "_hero": {"text": f"P{t['pos']}", "label": f"{snap['season']} constructors' championship"},
             "_team_id": tid, "_subject": tid, "_series": (k, n), "_next": nxt}
    return headline, sub, "\n".join(lines), [TEAM_TAGS.get(tid, t["team"]), "F1SeasonReview"], extra


def career_leaderboard(snap, rng, history):
    b = snap["_career_board"]
    rows = b["rows"]
    lead = rows[0]
    headline = pick(rng, [f"Most {b['short']} on the grid", f"Grid legends: {b['short']}"])
    sub = f"{b['label']} of every {snap['season']} driver, all time"
    lines = [f"🏆 {b['label']}: who leads among the {snap['season']} grid?", ""] + \
            [f"{i + 1}. {r['name']}: {r['value']}" for i, r in enumerate(rows[:5])] + \
            ["", f"👑 {lead['name']} leads with {lead['value']}.", "", "Who climbs this list next? 👇"]
    extra = {"_board": b}
    return headline, sub, "\n".join(lines), [surname(lead["name"]), "F1Records"], extra


def season_countdown(snap, rng, history):
    nx = snap["next_race"]
    races = snap.get("upcoming_races") or []
    d = nx["days_to_race"]
    headline = f"{d} days to go"
    sub = f"{nx['season']} season opener: {nx['race']}"
    lines = [f"⏳ {d} days until the {nx['season']} F1 season starts.", ""] + \
            [f"R{r['round']} {r['race']}: {r['date']}" for r in races[:4]] + ["", "Which race are you most excited for? 👇"]
    extra = {"_countdown": {"days": d, "races": races[:5]}}
    return headline, sub, "\n".join(lines), [nx["race"].replace(" ", ""), f"F1{nx['season']}", "F1Calendar"], extra


OFFSEASON_TYPES = ("driver_report", "team_report", "career_leaderboard", "season_countdown")


def choose(types, history):
    """Least-recently-used post type among the allowed ones."""
    last_used = {t: -1 for t in types}
    for i, h in enumerate(history):
        if h["post_type"] in last_used:
            last_used[h["post_type"]] = i
    return min(types, key=lambda t: (last_used[t], types.index(t)))


SHARE_LINES = {
    "driver_report": ["Send this to the biggest fan of this driver", "Send this to your F1 group chat"],
    "team_report": ["Send this to a fan of this team", "Send this to your F1 group chat"],
    "career_leaderboard": ["Send this to someone who'll argue with this list", "Send this to your F1 group chat"],
    "season_countdown": ["Send this to whoever you watch F1 with", "Send this to your F1 group chat"],
    "news": ["Send this to the friend who needs to hear this", "Send this to your F1 group chat"],
    "result_update": ["Send this to whoever posted the old result", "Send this to your F1 group chat"],
    "race_result": ["Send this to the friend who called this result", "Send this to your F1 group chat"],
    "qualifying_result": ["Send this to the friend who said {d} had no chance", "Send this to your F1 group chat"],
    "sprint_result": ["Send this to your F1 group chat"],
    "race_preview": ["Send this to whoever you're watching the race with", "Send this to your race-day crew"],
    "driver_standings": ["Send this to the friend backing the wrong driver", "Send this to your F1 group chat"],
    "constructor_standings": ["Send this to the fan who says their team is underrated", "Send this to your F1 group chat"],
    "head_to_head": ["Send this to the friend who rates the wrong teammate", "Tag the teammate you'd back"],
    "stat_spotlight": ["Send this to someone who'll argue with it", "Send this to the biggest F1 nerd you know"],
    "on_this_day": ["Send this to someone who remembers it", "Send this to your F1 group chat"],
}
REEL_HOOKS = {
    "driver_report": "2026 report card", "team_report": "Team report card", "career_leaderboard": "Grid legends",
    "season_countdown": "Countdown to lights out",
    "race_result": "Full result in 10 seconds", "news": "The story in numbers", "qualifying_result": "The grid is set",
    "stat_spotlight": "Wait for the top", "constructor_standings": "Team battle, by the numbers",
    "driver_standings": "The title fight, by the numbers", "sprint_result": "Sprint result",
    "race_preview": "Race week", "head_to_head": "Teammate wars", "on_this_day": "F1 history",
}


STAT_HEADLINES = {
    "wins": ["{s}: {v} wins and counting", "Most wins: {s}"],
    "podiums": ["{s}, podium machine", "{v} podiums for {s}"],
    "poles": ["{s} owns Saturday", "Pole king: {s}"],
    "front_rows": ["{s} lives on the front row", "Front-row regular: {s}"],
    "points_finishes": ["Mr Consistent: {s}", "{s} keeps scoring"],
    "dnfs": ["The unluckiest driver?", "Retirements: who's suffered most?"],
    "fastest_laps": ["{s}, fastest of all", "Fastest-lap king: {s}"],
    "positions_gained": ["{s}, the overtaking master", "Most places gained: {s}"],
    "avg_finish": ["{s}: best average finish", "Who finishes highest on average?"],
}


def stat_spotlight(snap, rng, metric):
    rev = metric == "avg_finish"
    ds = snap["season_stats"]
    if rev:
        ds = [r for r in ds if r["starts"] >= max(3, snap["round"] // 2)]
    ds = sorted(ds, key=lambda r: (r[metric] if rev else -r[metric], r["name"]))
    a = ds[0]
    label = METRIC_LABELS[metric]
    headline = pick(rng, STAT_HEADLINES[metric]).format(s=surname(a["name"]), v=num(a[metric]))
    sub = f"{label} in {snap['season']}, after round {snap['round']}"
    lines = [f"📊 {label}, {snap['season']} season so far:", ""] + \
            [f"{i + 1}. {r['name']} ({r['team']}): {num(r[metric])}" for i, r in enumerate(ds[:5])] + \
            ["", f"👀 {a['name']} has {num(a[metric])} from {a['starts']} starts.", "",
             "Did you expect this leaderboard? 👇"]
    return headline, sub, "\n".join(lines), [f"F1Stats{snap['season']}", surname(a["name"]), METRIC_TAGS[metric]]


# --------------------------------------------------------------------------- entry point
def write(cfg, snap, history, types, metrics, otd=None, story=None):
    rng = random.Random(snap["today"] + str(len(history)))
    last_used = {t: -1 for t in types}
    for i, h in enumerate(history):
        if h["post_type"] in last_used:
            last_used[h["post_type"]] = i
    ptype = choose(types, history)
    metric = None
    extra = {}
    if ptype == "stat_spotlight":
        def lead(m):
            vals = sorted((r[m] for r in snap["season_stats"]), reverse=(m != "avg_finish"))
            return (vals[0] - vals[1]) if len(vals) > 1 else 0
        usable = [m for m in metrics if m == "avg_finish" or max(r[m] for r in snap["season_stats"]) > 0]
        metric = max(usable or metrics, key=lambda m: abs(lead(m)) + rng.random())
        h, s, c, t = stat_spotlight(snap, rng, metric)
    elif ptype in OFFSEASON_TYPES:
        h, s, c, t, more = globals()[ptype](snap, rng, history)
        extra.update(more)
    elif ptype == "news":
        extra["_story"] = story
        h, s, c, t = news(snap, rng, story)
        extra["cover_headline"] = f"“{story['quote']}”"
        extra["cover_subline"] = f"Reported by {', '.join(story['sources'][:3])}  ·  swipe for the numbers"
    elif ptype == "on_this_day":
        ev = rng.choice(otd)
        extra["_otd"] = ev
        h, s, c, t = on_this_day(snap, rng, ev)
    else:
        h, s, c, t = globals()[ptype](snap, rng)
    # Share prompt: DM sends are Instagram's strongest signal for reaching non-followers
    share = rng.choice(SHARE_LINES.get(ptype, ["Send this to your F1 group chat"]))
    if "{d}" in share:
        q = snap.get("latest_qualifying")
        share = share.format(d=surname(q["results"][0]["name"])) if q else "Send this to your F1 group chat"
    lines = c.rstrip().split("\n")
    question = lines[-1].replace(" 👇", "").strip()
    teaser = extra.get("_next")
    if not teaser and snap.get("rounds_remaining", 1) == 0:
        q, _ = report_queue(snap, history, "driver")
        if q:
            nst = next(r for r in snap["driver_standings"] if r["name"] == q[0])
            teaser = f"Coming up: {snap['season']} report card for P{nst['pos']}"
    teaser = teaser or next_teaser(snap, ptype)
    c = "\n".join([seo_title(snap, ptype, metric, extra.get("_otd"), h), ""] + lines +
                  ["", f"🔔 Follow {cfg['handle']} · {teaser}.", f"📩 {share}."])
    return {"post_type": ptype, "metric": metric, "headline": h, "subline": s, "caption": c,
            "hashtags": hashtags(cfg, t, snap["season"]), "share_line": share, "question": question,
            "reel_hook": REEL_HOOKS.get(ptype, "F1 in numbers"), "teaser": teaser, **extra}
