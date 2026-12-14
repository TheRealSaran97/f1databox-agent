# f1.databox: Autonomous Instagram Agent

Every day, with no human involved, the agent:

1. **Pulls live F1 data** (results, standings, qualifying, schedule, circuit history) from the free Jolpica-F1 API.
2. **Decides what to post:**
   - **The day after a race:** the race result card (top 10, positions gained or lost, fastest lap).
   - **In race week (up to 3 days before):** a race preview with a countdown, session times in IST and past winners at the circuit.
   - **On other days:** Claude picks the strongest story from the drivers' or constructors' standings, teammate qualifying head-to-heads, or a stat spotlight (wins, poles, podiums, DNFs, places gained, and more). It never repeats an angle it used recently.
3. **Writes it:** the headline, caption, hook question and hashtags, built straight from the data by a **free built-in writer** (no AI service, no key, no billing). If you add a Claude API key later, it switches to Claude-written captions automatically, with a checker that rejects any number not in the data.
4. **Designs the card** in the f1.databox style (dark background, team colours, condensed headlines).
5. **Publishes** to Instagram through the official Graph API and logs it in `history.json`.

### Built for reach
- **Instant results:** on race weekends the agent checks every 15 minutes and posts **qualifying, sprint and race results** as soon as the data is published, while people are still talking about it.
- **Reels:** results, stat spotlights and team standings go out as animated 9:16 Reels (rows wipe in like growing bars). Reels reach the most non-followers. They come with original, royalty-free music (`audio/`, made by `tools/make_music.py`). The `music` section of `config.yaml` sets which track goes with each post type.
- **Carousels:** previews, standings and head-to-heads go out as swipeable carousels: a bold hook slide, the data, an extra data slide, and a share-prompt slide.
- **Built for DM shares:** every caption and Reel ends with a "Send this to…" line, because DM sends are Instagram's strongest signal for reaching new people.
- **More variety:** qualifying, sprint, "on this day" history, stat spotlights, teammate battles, standings and race previews.
- **Daily rhythm:** one regular post per day after `daily_post_hour` (7 PM IST), plus instant result posts. `max_posts_per_day` caps the total.
- **Safe fallbacks:** if a Reel or carousel fails to publish, the agent automatically posts a single image instead.

- **YouTube Shorts (semi-automatic):** every post also becomes a 9:16 Short. The agent opens a GitHub issue titled **"🎬 YouTube Short ready"** with a download link, a ready-to-copy title, description and tags, and the upload steps. GitHub notifies you, you upload it from the YouTube app, and then you close the issue. Turn it off or limit it in `config.yaml` under `youtube_shorts`.

Change any of this in `config.yaml` under `formats`. To post immediately, go to **Actions → Daily Instagram post → Run workflow** and tick **"Post now"**.

The cards use no F1 logos, team logos or photos, only data and team colours, which keeps the page clear of copyright strikes.

## One-time setup

Visual guide: [Step 1](docs/setup/setup_step_1.png) · [Step 2](docs/setup/setup_step_2.png) · [Step 3](docs/setup/setup_step_3.png) · [Step 4](docs/setup/setup_step_4.png)
 (about 30 minutes)

### 1. Instagram account
- Switch your Instagram to a **Professional account** (Business or Creator): *Settings → Account type and tools*.

### 2. Get API access (Meta)
1. Go to <https://developers.facebook.com> → **My Apps → Create App** → use case **"Manage messaging & content on Instagram"** (Instagram API with Instagram Login).
2. In the app, open **Instagram → API setup with Instagram login** → **Add account** and log in with your Instagram.
3. Generate an **access token** with the permissions `instagram_business_basic` and `instagram_business_content_publish`.
4. Copy the **token** and your **Instagram user ID** (both are shown on that page).
5. `config.yaml` is already set to `graph.instagram.com` for this kind of token.

*(Alternative: if you link Instagram to a Facebook Page and use Facebook Login, keep `graph.facebook.com`. A **System User token** from Business Settings never expires.)*

### 3. Claude API key (optional, skip it)
Not needed: the built-in writer is free. If you ever want AI-written captions, add a secret named `ANTHROPIC_API_KEY` from platform.claude.com (requires paid credit).

### 4. Put it on GitHub
1. Create a new **public** repository and upload all these files. It has to be public so Instagram can fetch the image; if you want it private, see "Private repo" below.
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `IG_USER_ID` (optional: the agent finds it automatically from the token)
   - `IG_ACCESS_TOKEN`
3. Go to **Settings → Actions → General → Workflow permissions** and choose **Read and write**.

### 5. Make it yours
Edit `config.yaml` to change the voice, hashtag count, timezone or team colours.

### 6. Test, then go live
- **Actions tab → Daily Instagram post → Run workflow** publishes one post immediately.
- After that it posts automatically every day at **7:07 PM IST**. To change the time, edit the `cron` line in `.github/workflows/daily-post.yml` (it uses UTC).

To preview locally without posting, run:
```bash
pip install -r requirements.txt
python agent.py --dry-run     # writes posts/<date>.jpg and prints the caption
```

---

## Good to know
- **Private repo:** set `image_host: "imgbb"` in `config.yaml` and add an `IMGBB_API_KEY` secret (free from <https://api.imgbb.com>).
- **Token expiry:** Instagram Login tokens last 60 days. The workflow refreshes yours daily so it stays alive. If posting ever fails with error 190, generate a new token and update the secret.
- **Safety:** the agent skips the run if it already posted today, retries on API hiccups, and keeps every image and caption in `posts/` as an audit trail.
- **Limits:** Instagram allows 100 API posts per 24 hours, so one a day is well within that.
- **Failures:** GitHub emails you when a workflow fails.


## Daily F1 news (between race weekends)
Once a day (from 1 PM IST) on non-race-weekend days, the agent reads the F1 feeds (Formula1.com, Autosport,
Motorsport.com, The Race, ESPN), groups articles about the same story, and posts the strongest **verified**
one as a **"News + Numbers"** carousel: the headline quoted with credit to its sources, then the driver's or
team's career and season numbers.
- **Verified only:** at least 2 outlets, or Formula1.com. Rumour wording ("linked", "reportedly", "could",
  "in talks"…) and other series (F2, WEC, IndyCar…) are skipped.
- **Original:** only the headline is quoted. Article text and photos are never copied, and the numbers are
  our own, from the data.
- **No repeats:** stories already covered in the last 7 days are skipped.
- Settings are under `news:` in `config.yaml`. Set `enabled: false` to turn it off.

## 3D Reels made in Blender, with voiceover

Every Reel is now built in four steps (`reel3d/`):

1. **Script:** written from the post itself, so either the day's verified F1 story (headline quote with credit, then our season and career numbers) or the day's data post. Facts come only from the data feed and the verified story; nothing is invented.
2. **Voiceover:** an offline neural voice (Kokoro, `reel_3d.voice` in `config.yaml`) reads the script.
3. **Blender shots:** a 3D rear wing that flips (glowing in the story team's colour for news), then either rising 3D data bars or a wing orbit. Rendered with Cycles on the GitHub runner, in about 5–10 minutes.
4. **Compose:** title cards timed to the voice, burnt-in subtitles, music that ducks under the voice, and whooshes on each cut.

Blender is mandatory (`reel_3d.always: true`): if a render fails, it retries with lighter settings; if that also fails, nothing is posted, an alert issue opens and the next run (15 minutes later) tries again.

## Posting a hand-made Reel (queue)

Put a folder in `queue/` with `reel.mp4`, `caption.txt`, `meta.json` (at least `{"headline": "..."}`) and an optional `cover.jpg`, then push it. The push starts the agent, which posts it straight away and moves it to `posts/`.

You can also queue just a **script**: `script.json` (lines + on-screen beats) instead of `reel.mp4`. The agent films it in Blender with the voiceover at post time. Add `"post_at": "2026-12-14T19:40"` (IST) to `meta.json` to schedule it, and `"kind": "daily"` to make it that day's daily post.

## Reliability and monitoring
- **No double posts:** before posting, the agent checks your recent Instagram posts and skips anything already there.
- **No wrong numbers:** result posts wait until the classification looks complete (enough drivers, positions 1–10 and a time for P1).
- **Corrections:** if the official race result changes after posting (for example after post-race penalties), the agent posts an **updated result** card listing what changed. This happens at most once per race.
- **Data outages:** if the F1 data feed is down, runs end quietly instead of failing every 15 minutes. After 6 hours an alert issue is opened, and it closes itself when the feed recovers.
- **Daily connection check:** a read-only Instagram check runs once a day. If it fails, an **"⚠️ Instagram connection problem"** issue is opened with the fix steps, and it closes itself once the check passes again.
- **Weekly health report** (Mondays): posts published, failed runs, how many scheduled checks GitHub actually ran, token status and the next race.
- **Cleanup:** rendered images and videos older than `keep_media_days` (30) are deleted. Captions and history are kept.

### Reliable scheduling (optional, recommended)
GitHub often delays or skips scheduled runs. To trigger the agent on time from a free external scheduler:
1. On GitHub, go to **Settings → Developer settings → Fine-grained tokens → Generate new token**. Choose **only** this repository, set the permission **Actions: Read and write**, and copy the token.
2. On **cron-job.org** (free), create a job:
   - URL: `https://api.github.com/repos/TheRealSaran97/f1databox-agent/actions/workflows/daily-post.yml/dispatches`
   - Method: **POST**, every **15 minutes**
   - Headers: `Authorization: Bearer <your token>`, `Accept: application/vnd.github+json`
   - Body: `{"ref":"main"}`
3. Leave the GitHub schedule in place as a backup. Duplicate runs are safe, because the agent never posts the same thing twice.
