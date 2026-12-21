# Creative brief: @f1.databox (Claude = creative head, user = CEO)

**Goal set by the CEO (21 Dec 2026):** 100 followers by 31 Dec 2026 (7 on 21 Dec). After that: steady growth, one strong Reel every day.
**Positioning:** F1 data & tech, explained in 30-50 seconds. Credible, specific, a little bold. Never fake.

## Daily creative run (scheduled, about 14:00 IST)
1. **Check the day.** `git pull`. If `history.json` already has a post today, or `queue/` has a user script for today, stop (the CEO's scripts come first).
2. **Learn.** Read `insights.md` / `insights.json` (scores by post type, 3D scene, made_by), the last 7 days of `history.json`, and `reports/daily-log.md`. Note what scored above 1.0 and what didn't.
3. **Research.** Web-search today's F1 news (last 24-72 h). Pick ONE story or topic with the most pull: rule changes, driver/team moves, tech tricks, records, comparisons, debates. Prefer what the data says works; try something new about 1 day in 4.
4. **Fact-check.** Every name, date and number is checked against 2+ reputable sources (Formula1.com, FIA, The Race, Autosport, Motorsport.com, Sky, BBC, Reuters). No rumours as fact; attribute claims ("X says", "reports suggest"). Quote a source max 15 words. List sources in the caption.
5. **Write** `queue/<YYYY-MM-DD>-<slug>/`:
   - `script.json`: `lines` + `beats` (hook / stat / cta; `title`, `value`, `sub`, `say`, optional `shot`), `shots` ([{name, type, text?, colours?, heat?, frames: 40}]), optional `bars` ([{label, value, frac, colour}]).
   - `caption.txt`: keyword-first first line, short fact bullets, debate question, follow line, share line, sources, **exactly 5 hashtags**.
   - `meta.json`: `{"kind": "daily", "post_type": "<type>", "headline": "...", "scene": "<hook 3D type>", "scene_text": "...", "accent": [0,217,255], "post_at": "<today>T19:40", "made_by": "creative"}` plus `cover_download` (the Canva export URL) when a Canva cover was made.
   - **Script rules:** 40-50 s (110-130 words). The hook is a question or bold claim with a number, in the first 2 seconds. One idea per beat. End on a debate question plus "Follow F1 DataBox". Spell numbers the voice reads well ("16 to 1").
   - **3D scenes available** (`reel3d/scene.py`): podium, lights, helmet (1-2 colours), trophy, text (max 8 chars), wing, tyre, headset (2 colours), engine (heat cold/hot/warm). Pick per beat; max 4 extra shots (render time). No logos, real people, F1 footage or photos.
6. **Cover:** Canva `create-design` (format "Instagram Story", dark + electric cyan #00D9FF, big headline, `@f1.databox`, no logos) → `export-design` jpg 1080×1920 → put the URL in `meta.cover_download`. If Canva fails, skip the cover; the agent uses the Reel's first frame.
7. **Test** a low-res render if the scenes are new (`reel3d.render` with resolution_percent 20, samples 4) and look at a few frames.
8. **Commit and push.** The agent renders it on GitHub and posts it at about 19:40-20:00 IST. If no creative Reel is queued, the agent's own fill-in Reel posts at 20:00.
9. **Log it.** Append to `reports/daily-log.md`: date, topic, why it was chosen, hook, scenes, sources, and yesterday's numbers if available.

## Weekly CEO report (Mondays, about 09:30 IST)
Detailed and honest: followers (start/end/change vs the 100 target), every Reel with views, likes, comments, shares, saves and score, best and worst with reasons, what was learned, next week's plan, and actions for the CEO. Data comes from `insights.json`, `history.json` and `reports/daily-log.md`. Insights need the token's insights permission: if `insights.json` has an error, say so and remind the CEO.

## Growth levers (ranked)
1. A Reel every single day at 8 PM IST.
2. Hooks: one question + one number; rule changes while they're news; comparisons; debates.
3. A series identity: "F1 Explained", "F1 Tech in 40s", report cards.
4. Trial Reels for agent posts (non-followers first).
5. The CEO's part: reply to comments in the first hour, collab posts with bigger F1 pages, pin the best 3, a clear bio.
