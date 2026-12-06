"""Real F1 data from the free Jolpica-F1 API (Ergast-compatible). No numbers are ever invented."""
import datetime as dt
import time
from collections import defaultdict

import requests

BASE = "https://api.jolpi.ca/ergast/f1"


def _get(path, **params):
    params.setdefault("limit", 100)
    for attempt in range(4):
        try:
            r = requests.get(f"{BASE}/{path}.json", params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(0.3)  # be polite to the free API
            return r.json()["MRData"]
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"F1 API kept rate-limiting {path}")


def _all_races(path, key):
    """Page through endpoints whose rows are split across Races (results, qualifying)."""
    races, offset = {}, 0
    while True:
        md = _get(path, offset=offset)
        for race in md["RaceTable"]["Races"]:
            rnd = (int(race["season"]), int(race["round"]))  # season too: circuit history spans years
            if rnd not in races:
                races[rnd] = {**race, key: []}
            races[rnd][key].extend(race.get(key, []))
        offset += int(md["limit"])
        if offset >= int(md["total"]):
            break
    return [races[k] for k in sorted(races)]


def _name(d):
    return f"{d['givenName']} {d['familyName']}"


def _finished(status):
    return status == "Finished" or status.startswith("+") or status == "Lapped"


def season_stats(season):
    results = _all_races(f"{season}/results", "Results")
    quali = _all_races(f"{season}/qualifying", "QualifyingResults")
    s = defaultdict(lambda: defaultdict(float))
    info = {}
    for race in results:
        for r in race["Results"]:
            d = r["Driver"]
            k = d["driverId"]
            info[k] = {"name": _name(d), "code": d.get("code", d["familyName"][:3].upper()),
                       "team": r["Constructor"]["name"], "team_id": r["Constructor"]["constructorId"]}
            pos, grid = int(r["position"]), int(r.get("grid", 0) or 0)
            st = s[k]
            st["starts"] += 1
            st["wins"] += pos == 1
            st["podiums"] += pos <= 3
            st["points_finishes"] += float(r["points"]) > 0
            st["dnfs"] += not _finished(r["status"])
            st["fastest_laps"] += r.get("FastestLap", {}).get("rank") == "1"
            st["_finish_sum"] += pos
            st["_best"] = min(st["_best"] or 99, pos)
            if grid > 0:
                st["positions_gained"] += grid - pos
    for race in quali:
        for q in race["QualifyingResults"]:
            k = q["Driver"]["driverId"]
            s[k]["poles"] += q["position"] == "1"
            s[k]["front_rows"] += int(q["position"]) <= 2
        by_team = defaultdict(list)
        for q in race["QualifyingResults"]:
            by_team[q["Constructor"]["constructorId"]].append(q)
        for team, qs in by_team.items():
            if len(qs) == 2:
                a, b = sorted(qs, key=lambda q: int(q["position"]))
                s[a["Driver"]["driverId"]]["_h2h_" + b["Driver"]["driverId"]] += 1
                s[b["Driver"]["driverId"]]["_h2h_" + a["Driver"]["driverId"]] += 0

    drivers = []
    for k, st in s.items():
        if k not in info or not st["starts"]:
            continue
        row = {**info[k], "driver_id": k}
        for m in ("starts", "wins", "podiums", "poles", "front_rows", "points_finishes", "dnfs",
                  "fastest_laps", "positions_gained"):
            row[m] = int(st[m])
        row["avg_finish"] = round(st["_finish_sum"] / st["starts"], 2)
        row["best_finish"] = int(st["_best"]) if st["_best"] else None
        drivers.append(row)

    # Teammate qualifying head-to-head (pairs who both qualified in the same race)
    h2h, seen = [], set()
    for k, st in s.items():
        for key, wins in st.items():
            if key.startswith("_h2h_"):
                other = key[5:]
                pair = tuple(sorted((k, other)))
                if pair in seen or k not in info or other not in info:
                    continue
                seen.add(pair)
                a, b = pair
                h2h.append({"team": info[a]["team"], "team_id": info[a]["team_id"],
                            "a": info[a]["code"], "a_name": info[a]["name"], "a_wins": int(s[a].get("_h2h_" + b, 0)),
                            "b": info[b]["code"], "b_name": info[b]["name"], "b_wins": int(s[b].get("_h2h_" + a, 0))})
    h2h = [x for x in h2h if x["a_wins"] + x["b_wins"] >= 3]
    h2h.sort(key=lambda x: x["team"])
    return drivers, h2h, len(results)


def driver_standings(season):
    md = _get(f"{season}/driverStandings")
    lists = md["StandingsTable"]["StandingsLists"]
    if not lists:
        return [], 0
    rows = [{"pos": int(x["position"]), "name": _name(x["Driver"]), "code": x["Driver"].get("code", ""),
             "team": x["Constructors"][-1]["name"], "team_id": x["Constructors"][-1]["constructorId"],
             "points": float(x["points"]), "wins": int(x["wins"])} for x in lists[0]["DriverStandings"]]
    return rows, int(lists[0]["round"])


def constructor_standings(season):
    md = _get(f"{season}/constructorStandings")
    lists = md["StandingsTable"]["StandingsLists"]
    if not lists:
        return []
    return [{"pos": int(x["position"]), "team": x["Constructor"]["name"], "team_id": x["Constructor"]["constructorId"],
             "points": float(x["points"]), "wins": int(x["wins"])} for x in lists[0]["ConstructorStandings"]]


def last_race(season):
    races = _get(f"{season}/last/results")["RaceTable"]["Races"]
    if not races:
        return None
    r = races[0]
    rows = []
    for x in r["Results"]:
        rows.append({"pos": int(x["position"]), "name": _name(x["Driver"]), "code": x["Driver"].get("code", ""),
                     "team": x["Constructor"]["name"], "team_id": x["Constructor"]["constructorId"],
                     "grid": int(x.get("grid", 0) or 0), "points": float(x["points"]), "status": x["status"],
                     "time": x.get("Time", {}).get("time", x["status"]),
                     "fastest_lap": x.get("FastestLap", {}).get("rank") == "1"})
    return {"season": r["season"], "round": int(r["round"]), "race": r["raceName"], "date": r["date"],
            "circuit": r["Circuit"]["circuitName"], "country": r["Circuit"]["Location"]["country"], "results": rows}


def schedule(season="current"):
    md = _get(f"{season}/races")
    out = []
    for r in md["RaceTable"]["Races"]:
        sessions = {}
        for key, label in (("FirstPractice", "Practice 1"), ("SprintQualifying", "Sprint Quali"),
                           ("SprintShootout", "Sprint Quali"), ("Sprint", "Sprint"), ("Qualifying", "Qualifying")):
            if key in r:
                sessions[label] = f"{r[key]['date']}T{r[key].get('time', '00:00:00Z')}"
        sessions["Race"] = f"{r['date']}T{r.get('time', '00:00:00Z')}"
        out.append({"season": r["season"], "round": int(r["round"]), "race": r["raceName"],
                    "circuit": r["Circuit"]["circuitName"], "circuit_id": r["Circuit"]["circuitId"],
                    "locality": r["Circuit"]["Location"]["locality"], "country": r["Circuit"]["Location"]["country"],
                    "date": r["date"], "sessions": sessions})
    return out


def circuit_winners(circuit_id):
    races = _all_races(f"circuits/{circuit_id}/results/1", "Results")
    winners = [{"season": r["season"], "name": _name(r["Results"][0]["Driver"]),
                "team": r["Results"][0]["Constructor"]["name"], "team_id": r["Results"][0]["Constructor"]["constructorId"]}
               for r in races if r["Results"]]
    winners.sort(key=lambda w: w["season"])
    counts = defaultdict(int)
    for w in winners:
        counts[w["name"]] += 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
    return {"races_held": len(winners), "recent_winners": winners[-5:][::-1],
            "most_wins": [{"name": n, "wins": c} for n, c in top]}


def snapshot(today=None):
    """Everything the agent needs to decide today's post."""
    today = today or dt.date.today()
    sched = schedule("current")
    season = int(sched[0]["season"]) if sched else today.year
    standings, rnd = driver_standings(season)
    total_rounds = len(sched)
    if not standings:  # new season hasn't started: use last season's data
        season -= 1
        standings, rnd = driver_standings(season)
        total_rounds = len(schedule(season))
    lr = last_race(season)
    upcoming = [r for r in sched if dt.date.fromisoformat(r["date"]) >= today]
    nxt = upcoming[0] if upcoming else None
    if nxt:
        nxt = {**nxt, "days_to_race": (dt.date.fromisoformat(nxt["date"]) - today).days}
        try:
            nxt["history"] = circuit_winners(nxt["circuit_id"])
        except Exception:
            nxt["history"] = None
    # Results from the current race weekend (for instant posts)
    weekend = {}
    for wk in ([nxt] if nxt else []) + ([{"season": str(season), "round": lr["round"]}] if lr else []):
        key = (int(wk["season"]), int(wk["round"]))
        if key in weekend:
            continue
        weekend[key] = True
        try:
            q = qualifying_result(*key)
            sp = sprint_result(*key)
        except Exception:
            q = sp = None
        if q and "qualifying" not in weekend:
            weekend["qualifying"] = q
        if sp and "sprint" not in weekend:
            weekend["sprint"] = sp
    drivers, h2h, rounds_done = season_stats(season)
    cons = constructor_standings(season)
    for table in (standings, cons):  # precomputed gaps so the writer never does arithmetic
        for i, row in enumerate(table):
            row["gap_to_leader"] = table[0]["points"] - row["points"]
            row["gap_to_car_ahead"] = table[i - 1]["points"] - row["points"] if i else 0
    return {
        "today": today.isoformat(),
        "season": season, "round": rnd, "total_rounds": total_rounds,
        "last_race": lr,
        "days_since_last_race": (today - dt.date.fromisoformat(lr["date"])).days if lr else None,
        "next_race": nxt,
        "driver_standings": standings,
        "constructor_standings": cons,
        "rounds_remaining": max(0, total_rounds - rnd),
        "season_stats": drivers,
        "teammate_quali_h2h": h2h,
        "upcoming_races": [{"round": r["round"], "race": r["race"], "date": r["date"], "country": r["country"],
                            "season": r["season"]} for r in upcoming[:5]],
        "latest_qualifying": weekend.get("qualifying"),
        "latest_sprint": weekend.get("sprint"),
    }


# --------------------------------------------------------------------------- session results (instant posts)
def _classification(rows, key_time="Time"):
    out = []
    for x in rows:
        out.append({"pos": int(x["position"]), "name": _name(x["Driver"]), "code": x["Driver"].get("code", ""),
                    "team": x["Constructor"]["name"], "team_id": x["Constructor"]["constructorId"],
                    "grid": int(x.get("grid", 0) or 0), "points": float(x.get("points", 0)),
                    "status": x.get("status", ""), "time": x.get(key_time, {}).get("time", x.get("status", "")),
                    "fastest_lap": x.get("FastestLap", {}).get("rank") == "1"})
    return out


def qualifying_result(season, rnd):
    races = _get(f"{season}/{rnd}/qualifying")["RaceTable"]["Races"]
    if not races or not races[0].get("QualifyingResults"):
        return None
    r = races[0]
    rows = []
    for q in r["QualifyingResults"]:
        best = q.get("Q3") or q.get("Q2") or q.get("Q1") or ""
        rows.append({"pos": int(q["position"]), "name": _name(q["Driver"]), "code": q["Driver"].get("code", ""),
                     "team": q["Constructor"]["name"], "team_id": q["Constructor"]["constructorId"],
                     "time": best, "session": "Q3" if q.get("Q3") else ("Q2" if q.get("Q2") else "Q1")})
    pole = _secs(rows[0]["time"])
    for row in rows:
        s = _secs(row["time"])
        row["gap"] = "POLE" if row["pos"] == 1 else (f"+{s - pole:.3f}" if s and pole and row["session"] == "Q3" else row["session"])
    return {"season": r["season"], "round": int(r["round"]), "race": r["raceName"], "date": r["date"], "results": rows}


def sprint_result(season, rnd):
    races = _get(f"{season}/{rnd}/sprint")["RaceTable"]["Races"]
    if not races or not races[0].get("SprintResults"):
        return None
    r = races[0]
    return {"season": r["season"], "round": int(r["round"]), "race": r["raceName"], "date": r["date"],
            "results": _classification(r["SprintResults"])}


def _secs(t):
    try:
        m, s = t.split(":") if ":" in t else ("0", t)
        return int(m) * 60 + float(s)
    except (ValueError, AttributeError):
        return None


def on_this_day(today):
    """Past Grands Prix held on today's calendar date, with their podiums."""
    md, races, offset = today.strftime("-%m-%d"), [], 0
    while True:
        page = _get("races", offset=offset)
        races += [r for r in page["RaceTable"]["Races"] if r["date"].endswith(md) and int(r["season"]) < today.year]
        offset += int(page["limit"])
        if offset >= int(page["total"]):
            break
    out = []
    for r in races:
        res = _get(f"{r['season']}/{r['round']}/results", limit=3)["RaceTable"]["Races"]
        if res and res[0].get("Results"):
            out.append({"season": r["season"], "race": r["raceName"], "circuit": r["Circuit"]["circuitName"],
                        "country": r["Circuit"]["Location"]["country"], "years_ago": today.year - int(r["season"]),
                        "podium": _classification(res[0]["Results"][:3])})
    return out


# --------------------------------------------------------------------------- career numbers (news posts)
def _total(path):
    return int(_get(path, limit=1)["total"])


def _titles(path, current_season, season_done):
    lists = _get(path)["StandingsTable"]["StandingsLists"]
    return [l["season"] for l in lists if season_done or int(l["season"]) < current_season]


def driver_career(driver_id, current_season, season_done=False):
    wins = _total(f"drivers/{driver_id}/results/1")
    seasons = _get(f"drivers/{driver_id}/seasons", limit=1)
    return {
        "starts": _total(f"drivers/{driver_id}/results"),
        "wins": wins,
        "podiums": wins + _total(f"drivers/{driver_id}/results/2") + _total(f"drivers/{driver_id}/results/3"),
        "poles": _total(f"drivers/{driver_id}/grid/1/results"),
        "titles": _titles(f"drivers/{driver_id}/driverStandings/1", current_season, season_done),
        "first_season": seasons["SeasonTable"]["Seasons"][0]["season"] if seasons["SeasonTable"]["Seasons"] else "",
        "seasons": int(seasons["total"]),
    }


def constructor_career(team_id, current_season, season_done=False):
    wins = _total(f"constructors/{team_id}/results/1")
    seasons = _get(f"constructors/{team_id}/seasons", limit=1)
    return {
        "starts": _total(f"constructors/{team_id}/races"),
        "wins": wins,
        "podiums": wins + _total(f"constructors/{team_id}/results/2") + _total(f"constructors/{team_id}/results/3"),
        "poles": _total(f"constructors/{team_id}/grid/1/results"),
        "titles": _titles(f"constructors/{team_id}/constructorStandings/1", current_season, season_done),
        "first_season": seasons["SeasonTable"]["Seasons"][0]["season"] if seasons["SeasonTable"]["Seasons"] else "",
        "seasons": int(seasons["total"]),
    }


CAREER_METRICS = {"wins": "Career wins", "podiums": "Career podiums", "poles": "Starts from pole",
                  "starts": "Career starts", "titles": "World titles"}


def career_metric(driver_id, metric, current_season, season_done=True):
    """One career number for a driver (few API calls, for the grid leaderboards)."""
    if metric == "wins":
        return _total(f"drivers/{driver_id}/results/1")
    if metric == "podiums":
        return sum(_total(f"drivers/{driver_id}/results/{p}") for p in (1, 2, 3))
    if metric == "poles":
        return _total(f"drivers/{driver_id}/grid/1/results")
    if metric == "starts":
        return _total(f"drivers/{driver_id}/results")
    if metric == "titles":
        return len(_titles(f"drivers/{driver_id}/driverStandings/1", current_season, season_done))
    raise ValueError(metric)
