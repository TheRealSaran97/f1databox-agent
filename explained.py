"""Weekly "F1 Explained" Reel.

What worked on YouTube (Dec 2026 research, see docs/content-playbook.md): one question + one number,
rule changes while they're news, comparisons, and showing how something works in 3D.

Each topic below is a fact-checked script (sources listed per topic). Every week the agent
RESEARCHES which topic is being talked about: it reads the last 7 days of headlines from the
news feeds, scores each topic by matching headlines, and picks the hottest one it hasn't done
recently. The best matching headline is quoted (max 15 words, with credit) as "in the news".
Then it builds the script, the Blender scene and the voiceover for that topic."""
import datetime as dt
import re

import news

# Every line here was checked against the sources listed. Keep numbers exact; update when rules change.
TOPICS = [
    {
        "id": "tyres_c6",
        "keywords": ["tyre", "tire", "pirelli", "compound", "c6", "intermediate", "pit stop"],
        "scene": "tyre", "scene_colours": [[230, 30, 40]],
        "title": "Why is F1's softest tyre coming back?",
        "seo": "F1 tyres explained: why Pirelli's C6 is back for 2027",
        "beats": [
            ("hook", "THE SOFTEST TYRE IS BACK", "", "Pirelli's 2027 range",
             "Why is Formula 1's softest tyre coming back?"),
            ("stat", "2026 RANGE", "C1 - C5", "Five slick compounds, three picked per race",
             "In 2026, Pirelli ran five slick compounds, from the hard C1 to the soft C5."),
            ("stat", "WHY C6 WAS CUT", "TOO CLOSE", "Not enough gap to the C5",
             "The C6 was dropped because it wasn't different enough from the C5."),
            ("stat", "2027", "C6 RETURNS", "Built for one-lap pace and more pit stops",
             "For 2027 it returns, built for maximum one-lap pace, to push teams into more pit stops."),
            ("stat", "WET WEATHER", "2 INTERS", "Two intermediate versions homologated",
             "Pirelli has also homologated two versions of the intermediate tyre."),
        ],
        "question": "More stops, more strategy. Good for racing?",
        "facts": ["2026: five slicks, C1 (hardest) to C5 (softest); 3 compounds picked per race",
                  "The C6 was dropped for 2026: not enough gap to the C5",
                  "2027: the C6 returns for max one-lap pace and more pit stops",
                  "Two intermediate versions homologated for 2027"],
        "tags": ["F1", "Formula1", "Pirelli", "F1Tyres", "F1Explained"],
        "sources": "Pirelli, Formula1.com, Autosport",
    },
    {
        "id": "overtake_mode",
        "keywords": ["overtake mode", "overtaking", "drs", "boost", "push-to-pass"],
        "scene": "text", "scene_text": "1 SEC",
        "title": "What replaced DRS in F1?",
        "seo": "F1 Overtake Mode explained: what replaced DRS",
        "beats": [
            ("hook", "WHAT REPLACED DRS?", "", "F1 explained", "What replaced DRS in Formula 1?"),
            ("stat", "SINCE 2026", "OVERTAKE MODE", "DRS was used from 2011 to 2025",
             "Since 2026, DRS is gone. Its replacement is called Overtake Mode."),
            ("stat", "THE TRIGGER", "1 SECOND", "Gap to the car ahead at the detection point",
             "Get within one second of the car ahead at the detection point, and you unlock extra electric power."),
            ("stat", "THE BONUS", "+0.5 MJ", "Extra energy, all at once or spread over the lap",
             "About half a megajoule more energy, usable all at once or spread across the lap."),
            ("stat", "THE DIFFERENCE", "NO WING", "It's hybrid power, not a flap",
             "Unlike DRS, it doesn't open a wing. It's pure hybrid power."),
        ],
        "question": "Better than DRS, or worse?",
        "facts": ["Overtake Mode replaced DRS (used 2011-2025) from 2026",
                  "Unlocked within 1 second of the car ahead at the detection point",
                  "About 0.5 MJ more energy, plus more power; use it all at once or spread it",
                  "It uses hybrid power, not a moving wing"],
        "tags": ["F1", "Formula1", "OvertakeMode", "DRS", "F1Explained"],
        "sources": "Formula1.com, Motorsport.com, Sky Sports",
    },
    {
        "id": "active_aero",
        "keywords": ["active aero", "straight mode", "corner mode", "wing", "macarena", "aero"],
        "scene": "wing",
        "title": "Why do F1 wings open on every straight?",
        "seo": "F1 active aero explained: Straight Mode vs Corner Mode",
        "beats": [
            ("hook", "WINGS THAT MOVE", "", "F1 active aero, explained",
             "Why do Formula 1 wings now open on every straight?"),
            ("stat", "SINCE 2026", "FRONT + REAR", "Both wings change angle",
             "Since 2026, both the front and the rear wings move."),
            ("stat", "STRAIGHT MODE", "LOW DRAG", "Marked zones, every driver, no 1-second rule",
             "In Straight Mode they open in marked zones to cut drag, and every driver can use it."),
            ("stat", "CORNER MODE", "MAX GRIP", "Back the moment the driver brakes or lifts",
             "The moment a driver brakes or lifts, the car snaps back to Corner Mode for maximum grip."),
            ("stat", "2027", "300 MS", "Switch time, down from 400 ms, both ways",
             "And for 2027, the switch must happen in 300 milliseconds, down from 400."),
        ],
        "question": "Should F1 keep active aero?",
        "facts": ["Since 2026 both front and rear wings move",
                  "Straight Mode: low drag in designated zones, available to every driver",
                  "Corner Mode returns as soon as the driver brakes or lifts",
                  "2027: switch time 300 ms (was 400 ms), both directions"],
        "tags": ["F1", "Formula1", "ActiveAero", "F1Tech", "F1Explained"],
        "sources": "Formula1.com, ESPN, Silverstone, Motorsport.com",
    },
    {
        "id": "power_unit",
        "keywords": ["power unit", "engine", "mgu", "battery", "energy", "sustainable fuel", "compression"],
        "scene": "text", "scene_text": "50/50",
        "title": "Is half of an F1 car's power now electric?",
        "seo": "F1 2026 engines explained: the 50/50 hybrid power unit",
        "beats": [
            ("hook", "HALF ELECTRIC?", "", "The 2026 F1 power unit", "Is half of an F1 car's power now electric?"),
            ("stat", "THE SPLIT", "50 / 50", "Combustion vs electric, roughly",
             "Since 2026, F1 power units aim for a roughly fifty-fifty split between combustion and electric power."),
            ("stat", "ELECTRIC MOTOR", "350 kW", "MGU-K, up from 120 kW",
             "The electric motor, the MGU-K, jumped from 120 to 350 kilowatts."),
            ("stat", "GONE", "MGU-H", "The exhaust-heat recovery unit was removed",
             "The complex MGU-H, which recovered energy from exhaust heat, was removed."),
            ("stat", "STILL HERE", "1.6L V6", "Turbo V6, on fully sustainable fuel",
             "The 1.6 litre turbo V6 stays, now running on fully sustainable fuel."),
        ],
        "question": "Do you miss the old engines?",
        "facts": ["Roughly 50/50 combustion vs electric power since 2026",
                  "MGU-K: 350 kW, up from 120 kW", "MGU-H removed",
                  "1.6-litre turbo V6 retained, 100% sustainable fuel"],
        "tags": ["F1", "Formula1", "F1Engine", "F1Tech", "F1Explained"],
        "sources": "Formula1.com, The Race, ESPN",
    },
    {
        "id": "cost_cap",
        "keywords": ["cost cap", "budget cap", "spending", "overspend", "financial regulations"],
        "scene": "text", "scene_text": "$215M",
        "title": "Why can F1 teams now spend $215 million?",
        "seo": "F1 cost cap explained: why it's now $215 million",
        "beats": [
            ("hook", "$215 MILLION", "", "The F1 cost cap, explained", "Why can F1 teams now spend 215 million dollars?"),
            ("stat", "2026 CAP", "$215M", "Up from $135M",
             "F1's cost cap rose from 135 to 215 million dollars for 2026."),
            ("stat", "THE CATCH", "+$80M", "Mostly costs that used to sit outside the cap",
             "That's 80 million more, but most of it covers costs that used to sit outside the cap."),
            ("stat", "THE RULE", "OVERSPEND = PENALTY", "Per team, per season",
             "It limits what each team spends per season, and overspending brings penalties."),
            ("stat", "ENGINES", "SEPARATE CAP", "Engine makers have their own limit",
             "Engine makers have their own, separate cap."),
        ],
        "question": "Should F1 lower the cap again?",
        "facts": ["Cost cap: $215M per team per season in 2026, up from $135M",
                  "Most of the +$80M covers items that used to be exempt",
                  "Overspending is penalised", "Power unit makers have a separate cap"],
        "tags": ["F1", "Formula1", "F1CostCap", "F1Business", "F1Explained"],
        "sources": "Formula1.com, Autosport, GPFans",
    },
    {
        "id": "points",
        "keywords": ["points system", "fastest lap", "championship points", "points format"],
        "scene": "podium",
        "title": "How many points is an F1 win worth?",
        "seo": "F1 points system explained: how many points is a win worth",
        "beats": [
            ("hook", "HOW MANY POINTS?", "", "The F1 points system", "How many points is a Formula 1 win worth?"),
            ("stat", "A WIN", "25", "Then 18, 15, 12, 10, 8, 6, 4, 2, 1",
             "A win is worth 25 points, then 18, 15, 12, 10, 8, 6, 4, 2 and 1 down to tenth."),
            ("stat", "FASTEST LAP", "0", "No bonus point since 2025",
             "Since 2025, there's no bonus point for the fastest lap."),
            ("stat", "SPRINTS", "8", "Winner gets 8, down to 1 for eighth",
             "Sprints pay 8 points to the winner, down to 1 for eighth."),
            ("stat", "PERFECT WEEKEND", "33", "Sprint win + race win",
             "So a perfect sprint weekend is worth 33 points."),
        ],
        "question": "Should the fastest lap point come back?",
        "facts": ["Race: 25-18-15-12-10-8-6-4-2-1 for the top 10",
                  "No fastest-lap bonus point since 2025", "Sprint: 8 down to 1 for the top 8",
                  "Max on a sprint weekend: 33 points"],
        "tags": ["F1", "Formula1", "F1Points", "F1Rules", "F1Explained"],
        "sources": "Formula1.com",
    },
    {
        "id": "penalty_points",
        "keywords": ["penalty points", "super licence", "race ban", "banned", "reprimand"],
        "scene": "text", "scene_text": "12",
        "title": "How close is an F1 driver to a race ban?",
        "seo": "F1 penalty points explained: how a driver gets a race ban",
        "beats": [
            ("hook", "ONE STEP FROM A BAN", "", "F1 penalty points, explained", "How close is an F1 driver to a race ban?"),
            ("stat", "THE LICENCE", "SUPER LICENCE", "Points added for driving offences",
             "Drivers collect penalty points on their super licence for driving offences."),
            ("stat", "THE LIMIT", "12 POINTS", "Within 12 months = next race banned",
             "Reach 12 points within 12 months, and you're banned for the next race."),
            ("stat", "THE RESET", "12 MONTHS", "Each point expires after a year",
             "Each point expires 12 months after it was given."),
            ("stat", "FIRST BAN", "2024", "Kevin Magnussen sat out Baku",
             "In 2024, Kevin Magnussen became the first driver banned this way."),
        ],
        "question": "Fair system, or too harsh?",
        "facts": ["Penalty points go on the super licence", "12 points in 12 months = one-race ban",
                  "Points expire after 12 months", "Kevin Magnussen: first ban under the system (2024)"],
        "tags": ["F1", "Formula1", "F1Rules", "PenaltyPoints", "F1Explained"],
        "sources": "FIA, Formula1.com",
    },
]


def matches(title, keywords):
    """Whole words/phrases only ("wing" must not match "following")."""
    t = title.lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", t) for k in keywords)


def due(cfg, history, now):
    """The explained Reel replaces the daily post on its weekday (default Wednesday), once a week."""
    ex = cfg.get("explained") or {}
    if not ex.get("enabled"):
        return False
    if now.weekday() != ex.get("weekday", 2):
        return False
    week_ago = (now.date() - dt.timedelta(days=6)).isoformat()
    return not any(h.get("post_type") == "explained" and h["date"] >= week_ago for h in history)


def research(cfg, history, topic_id=None):
    """Pick the topic people are talking about: score each topic by how many of this week's headlines
    mention it, skipping topics done in the last 6 weeks. Returns (topic, headline or None, score)."""
    recent = {h.get("subject") for h in history[-60:] if h.get("post_type") == "explained"}
    try:
        items, _ = news.fetch((cfg.get("news") or {}).get("feeds") or None, hours=24 * 7)
    except Exception:  # noqa: BLE001
        items = []
    best = []
    for i, t in enumerate(TOPICS):
        hits = [it for it in items if matches(it["title"], t["keywords"])]
        fresh = t["id"] not in recent
        best.append((fresh, len(hits), -i, t, hits))
    if topic_id:  # topic chosen by hand: still look for a genuinely matching headline
        best = [b for b in best if b[3]["id"] == topic_id] or best
    best.sort(key=lambda b: (b[0], b[1], b[2]), reverse=True)
    fresh, score, _, topic, hits = best[0]
    headline = max(hits, key=lambda it: it["when"]) if hits else None
    return topic, headline, score


def build(cfg, history, now, topic_id=None):
    """The post dict for the explained Reel, with its own script, scene and caption."""
    topic, headline, score = research(cfg, history, topic_id)
    beats, lines = [], []
    for kind, title, value, sub, say in topic["beats"]:
        b = {"kind": kind, "title": title, "sub": sub, "say": say}
        if value:
            b["value"] = value
        beats.append(b)
        lines.append(say)
    if headline:  # the research result goes on screen, credited
        beats[0]["quote"] = news.quote(headline["title"])
        beats[0]["sub"] = f"In the news · via {headline['source']}"
    q = topic["question"]
    beats.append({"kind": "cta", "title": q.upper(), "sub": f"FOLLOW {cfg['handle'].upper()}", "say": f"{q} Follow F1 DataBox."})
    lines.append(beats[-1]["say"])
    news_line = f"📰 In the news: “{news.quote(headline['title'])}” ({headline['source']})\n\n" if headline else ""
    caption = (f"{topic['seo']} 🔍\n\n{news_line}" + "\n".join(f"📊 {f}" for f in topic["facts"])
               + f"\n\n{q} Drop your take below 👇\n\n🔔 Follow {cfg['handle']} for F1 explained in 30 seconds."
               + f"\n📩 Send this to the friend who still asks about this every race.\n\nSources: {topic['sources']}")
    return {"post_type": "explained", "metric": None, "headline": topic["title"], "subline": "F1 explained",
            "caption": caption, "hashtags": topic["tags"][:5], "question": q, "teaser": "More F1 explained every week",
            "scene": topic["scene"], "scene_text": topic.get("scene_text"), "scene_colours": topic.get("scene_colours"),
            "_script": {"lines": lines, "beats": beats}, "_subject": topic["id"],
            "_research": {"topic": topic["id"], "headline_matches": score,
                          "headline": headline["title"] if headline else None}}
