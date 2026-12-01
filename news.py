"""Daily F1 news, verified and turned into original "News + Numbers" posts.

1. Read the F1 RSS feeds (official Formula1.com + major outlets).
2. Group articles about the same story (shared driver/team + overlapping headline words).
3. Keep only stories that are about a current F1 driver or team, are confirmed by enough outlets
   (or come from Formula1.com), and are not rumours or about another series.
4. Pick the strongest story we haven't covered, then add original career/season numbers from the data.
Only the headline is quoted (with credit). Article text and photos are never copied.
"""
import datetime as dt
import email.utils
import html
import re
import xml.etree.ElementTree as ET

import requests

DEFAULT_FEEDS = {
    "Formula1.com": "https://www.formula1.com/en/latest/all.xml",
    "Autosport": "https://www.autosport.com/rss/f1/news/",
    "Motorsport.com": "https://www.motorsport.com/rss/f1/news/",
    "The Race": "https://www.the-race.com/category/formula-1/feed/",
    "ESPN": "https://www.espn.com/espn/rss/f1/news",
}
OFFICIAL = {"Formula1.com"}
RUMOUR_WORDS = ["rumour", "rumor", "reportedly", "could ", "linked", "in talks", "considering", "eyeing",
                "set to", "speculat", "would ", "might ", "may ", "targets ", "interest in", "open to", "?"]
OTHER_SERIES = ["f2", "f3", "formula 2", "formula 3", "formula e", "motogp", "indycar", "wec", "le mans",
                "nascar", "imsa", "f1 academy", "super formula", "dtm", "wrc", "dakar", "esports", "karting"]
TEAM_ALIASES = {
    "red_bull": ["red bull"], "ferrari": ["ferrari"], "mercedes": ["mercedes"], "mclaren": ["mclaren"],
    "aston_martin": ["aston martin"], "alpine": ["alpine"], "williams": ["williams"],
    "rb": ["racing bulls", "visa cash app rb", "vcarb"], "haas": ["haas"], "sauber": ["sauber"],
    "audi": ["audi"], "cadillac": ["cadillac"],
}
STOP = set("the and for with from that this have has will into after over about their his her its are was were "
           "says said than more when what why how who new f1 formula one grand prix race gp team driver season "
           "2025 2026 2027".split())


def _tokens(title):
    return {w for w in re.findall(r"[a-z0-9']+", title.lower()) if len(w) > 2 and w not in STOP}


def fetch(feeds=None, hours=36, timeout=20):
    """All F1 headlines from the last `hours`, from every feed that answers."""
    feeds = feeds or DEFAULT_FEEDS
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    items, failed = [], []
    for source, url in feeds.items():
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": "f1databox-agent/1.0 (+github)"})
            r.raise_for_status()
            root = ET.fromstring(r.content)
        except Exception:  # noqa: BLE001 - one broken feed must not stop the others
            failed.append(source)
            continue
        for it in root.iter("item"):
            title = html.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            pub = it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or ""
            try:
                when = email.utils.parsedate_to_datetime(pub)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=dt.timezone.utc)
            except (TypeError, ValueError):
                when = dt.datetime.now(dt.timezone.utc)
            if title and when >= cutoff:
                items.append({"source": source, "title": title, "link": link, "when": when})
    return items, failed


def _entities(title, drivers, teams):
    """Current F1 drivers/teams mentioned in a headline."""
    low = title.lower()
    found = []
    for d in drivers:
        surname = d["name"].split()[-1].lower()
        if re.search(rf"\b{re.escape(surname)}\b", low):
            found.append(("driver", d["driver_id"]))
    for t in teams:
        for alias in TEAM_ALIASES.get(t["team_id"], [t["team"].lower()]):
            if re.search(rf"\b{re.escape(alias)}\b", low):
                found.append(("team", t["team_id"]))
                break
    return found


def stories(items, drivers, teams):
    """Group headlines about the same thing; return candidate stories, strongest first."""
    clusters = []
    for it in items:
        low = it["title"].lower()
        if any(s in low for s in OTHER_SERIES):
            continue
        it = {**it, "tokens": _tokens(it["title"]), "entities": _entities(it["title"], drivers, teams)}
        if not it["entities"]:
            continue  # we only post stories we can add our own numbers to
        for c in clusters:
            shared_entity = set(it["entities"]) & c["entities"]
            overlap = len(it["tokens"] & c["tokens"]) / max(1, len(it["tokens"] | c["tokens"]))
            if (shared_entity and overlap >= 0.2) or overlap >= 0.45:
                c["items"].append(it)
                c["tokens"] |= it["tokens"]
                c["entities"] |= set(it["entities"])
                break
        else:
            clusters.append({"items": [it], "tokens": set(it["tokens"]), "entities": set(it["entities"])})
    out = []
    for c in clusters:
        sources = sorted({i["source"] for i in c["items"]})
        official = bool(set(sources) & OFFICIAL)
        rep = next((i for i in c["items"] if i["source"] in OFFICIAL), None) or \
            min(c["items"], key=lambda i: len(i["title"]))
        rumour = any(w in rep["title"].lower() for w in RUMOUR_WORDS)
        # main subject: the entity named in the most headlines (drivers before teams on ties)
        counts = {}
        for i in c["items"]:
            for e in i["entities"]:
                counts[e] = counts.get(e, 0) + 1
        subject = max(counts, key=lambda e: (counts[e], e[0] == "driver"))
        newest = max(i["when"] for i in c["items"])
        out.append({"title": rep["title"], "link": rep["link"], "sources": sources, "official": official,
                    "rumour": rumour, "subject": subject, "tokens": sorted(c["tokens"]), "newest": newest,
                    "score": len(sources) * 2 + (2 if official else 0) + len(c["items"]) * 0.5})
    return sorted(out, key=lambda s: (-s["score"], -s["newest"].timestamp()))


def pick(cands, history, min_sources=2, days=7):
    """Strongest verified, non-rumour story we haven't already posted about recently."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    posted = [set(h.get("story_tokens") or []) for h in history if h.get("post_type") == "news" and h.get("date", "") >= since]
    for s in cands:
        if s["rumour"]:
            continue
        if len(s["sources"]) < min_sources and not s["official"]:
            continue
        toks = set(s["tokens"])
        if any(len(toks & p) / max(1, len(toks | p)) >= 0.35 for p in posted):
            continue
        return s
    return None


def quote(title, max_words=15):
    """Headline quoted with credit: keep it short (never more than 15 words)."""
    words = title.split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")
