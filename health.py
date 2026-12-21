"""Monitoring for the f1.databox agent: alert issues, a weekly health report, a daily Instagram
connection check, GitHub schedule statistics and old-media cleanup.

Everything here is best-effort: a monitoring problem must never stop a post.
"""
import datetime as dt
import os
import re
from pathlib import Path

import requests

ROOT = Path(__file__).parent
POSTS = ROOT / "posts"
API = "https://api.github.com"
ALERT_LABEL = "agent-alert"
REPORT_LABEL = "health-report"


def _gh():
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and tok):
        return None, None
    return repo, {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}


def _open_issues(label):
    repo, h = _gh()
    if not repo:
        return []
    r = requests.get(f"{API}/repos/{repo}/issues", headers=h, timeout=30,
                     params={"state": "open", "labels": label, "per_page": 50})
    return r.json() if r.ok else []


def open_issue_once(title, body, label=ALERT_LABEL, mention=""):
    """Open an alert issue unless one with the same title is already open."""
    repo, h = _gh()
    if not repo:
        print(f"[alert] {title}\n{body}")
        return None
    for i in _open_issues(label):
        if i["title"] == title:
            return i["html_url"]
    text = (f"@{mention} " if mention else "") + body
    r = requests.post(f"{API}/repos/{repo}/issues", headers=h, timeout=30,
                      json={"title": title, "body": text, "labels": [label]})
    return r.json().get("html_url") if r.ok else None


def close_issue(title, comment, label=ALERT_LABEL):
    """Close an open alert issue (e.g. once the problem has fixed itself)."""
    repo, h = _gh()
    if not repo:
        return
    for i in _open_issues(label):
        if i["title"] == title:
            requests.post(f"{API}/repos/{repo}/issues/{i['number']}/comments", headers=h, timeout=30,
                          json={"body": comment})
            requests.patch(f"{API}/repos/{repo}/issues/{i['number']}", headers=h, timeout=30,
                           json={"state": "closed"})


def run_stats(days=7):
    """How many workflow runs GitHub actually started, and how many failed."""
    repo, h = _gh()
    if not repo:
        return None
    since = (dt.datetime.utcnow() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    stats = {"scheduled": 0, "manual": 0, "failed": 0, "total": 0}
    url = f"{API}/repos/{repo}/actions/runs"
    params = {"created": f">={since}", "per_page": 100}
    for page in range(1, 11):
        r = requests.get(url, headers=h, params={**params, "page": page}, timeout=30)
        if not r.ok:
            break
        runs = r.json().get("workflow_runs", [])
        for run in runs:
            stats["total"] += 1
            stats["scheduled" if run["event"] == "schedule" else "manual"] += 1
            stats["failed"] += run.get("conclusion") == "failure"
        if len(runs) < 100:
            break
    return stats


def expected_scheduled_runs(days=7):
    # Fri-Mon (UTC): 4 checks an hour; Tue-Thu: 1 an hour
    return int(days / 7 * (4 * 24 * 4 + 3 * 24))


def token_check(cfg):
    """Read-only Instagram check: can the token still see the account and its publishing quota?"""
    base = f"https://{cfg['graph_api_host']}/{cfg['graph_api_version']}"
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    uid = os.environ.get("IG_USER_ID", "").strip()
    if not token:
        return False, "No IG_ACCESS_TOKEN secret is set."
    try:
        path = f"{uid}/content_publishing_limit" if uid else "me/assigned_instagram_accounts"
        r = requests.get(f"{base}/{path}", timeout=30,
                         params={"access_token": token, **({"fields": "quota_usage,config"} if uid else {})})
    except requests.RequestException as e:
        return True, f"Could not reach Instagram ({type(e).__name__}); not treated as a token problem."
    if r.ok:
        return True, r.text[:200]
    return False, r.text[:300].replace(token, "***")


def cleanup_media(days=30):
    """Delete rendered images/videos older than `days` (captions/json and history are kept)."""
    cutoff = dt.date.today() - dt.timedelta(days=days)
    removed = 0
    for f in POSTS.glob("*"):
        m = re.match(r"(\d{4}-\d{2}-\d{2})", f.name)
        if not m or f.suffix == ".json":
            continue
        try:
            if dt.date.fromisoformat(m.group(1)) < cutoff:
                f.unlink()
                removed += 1
        except ValueError:
            continue
    return removed


def weekly_report(cfg, history, snap, token_ok, token_detail, removed, now):
    week_ago = (now.date() - dt.timedelta(days=7)).isoformat()
    recent = [h for h in history if h.get("date", "") >= week_ago and h.get("media_id")]
    by_type, by_fmt = {}, {}
    for h in recent:
        by_type[h["post_type"]] = by_type.get(h["post_type"], 0) + 1
        by_fmt[h.get("format", "image")] = by_fmt.get(h.get("format", "image"), 0) + 1
    stats = run_stats(7)
    exp = expected_scheduled_runs(7)
    lines = [f"## 📊 f1.databox weekly health report ({now:%d %b %Y})", ""]
    lines.append(f"**Instagram connection:** {'✅ OK' if token_ok else '❌ Problem: ' + token_detail}")
    lines.append(f"**Posts in the last 7 days:** {len(recent)}")
    if recent:
        lines.append("- By type: " + ", ".join(f"{k} ×{v}" for k, v in sorted(by_type.items())))
        lines.append("- By format: " + ", ".join(f"{k} ×{v}" for k, v in sorted(by_fmt.items())))
        lines.append("")
        lines += [f"- {h['date']} · {h['post_type']} · [{h.get('headline', 'post')}]({h.get('permalink', '')})"
                  for h in recent[-10:]]
    lines.append("")
    if stats:
        pct = round(100 * stats["scheduled"] / exp) if exp else 0
        lines.append(f"**GitHub schedule:** {stats['scheduled']} of ~{exp} scheduled checks actually ran ({pct}%). "
                     f"Manual runs: {stats['manual']}. Failed runs: {stats['failed']}.")
        if pct < 50:
            lines.append("> ⚠️ GitHub is skipping many scheduled runs. Posts can be late. "
                         "See *Reliable scheduling* in the README to trigger the agent from cron-job.org (free).")
    nx = (snap or {}).get("next_race")
    if nx:
        lines.append(f"**Next race:** {nx['race']} on {nx['date']} ({nx['days_to_race']} days)")
    if removed:
        lines.append(f"**Cleanup:** removed {removed} media files older than {cfg.get('keep_media_days', 30)} days.")
    lines += ["", "_This report is opened automatically every Monday. Older reports are closed._"]
    repo, h = _gh()
    if not repo:
        print("\n".join(lines))
        return
    for old in _open_issues(REPORT_LABEL):
        requests.patch(f"{API}/repos/{repo}/issues/{old['number']}", headers=h, timeout=30, json={"state": "closed"})
    requests.post(f"{API}/repos/{repo}/issues", headers=h, timeout=30,
                  json={"title": f"📊 Weekly health report ({now:%d %b})", "body": "\n".join(lines),
                        "labels": [REPORT_LABEL]})


_weekly_report_base = weekly_report


def weekly_report(cfg, history, snap, token_ok, token_detail, removed, now):  # noqa: F811
    """Weekly report + a pointer to what's working (Insights loop)."""
    import os
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if repo:
        detail = f"{token_detail}\n\n📈 **What's working:** https://github.com/{repo}/blob/main/insights.md"
    else:
        detail = token_detail
    return _weekly_report_base(cfg, history, snap, token_ok, detail, removed, now)
