# Content playbook: what works (research, 15 Dec 2026)

Source: the most-viewed F1 3D / explainer videos on YouTube, pulled with Monid's YouTube search (about 60 videos), plus @wilfratf1's Instagram Reels.

## What gets views
| Pattern | Proof |
|---|---|
| Show how something works inside (cutaway / x-ray) | Animagraffs "How a Formula 1 Race Car Works": 10.5M views; a Honda V10 teardown: 1.85M |
| Real moments rebuilt in 3D | Senna reconstruction 1.76M; Grosjean 1.46M; Zhou 1.31M (Crashalong, made in Blender) |
| Rule changes explained while they're news | F1's 2026 rules video 3.0M; "2026 Power Unit Explained" 1.8M with 6,468 comments |
| Comparisons (X vs Y) | "F1's Fastest vs Slowest, 3D Analysis": 970K in 85 seconds |
| One question + one number | "How Does DRS Work?" 1.55M; "How Tiny F1 Engines Make 1000 HP" 1.53M |
| Pure cinematic CGI | Only 200-370K: pretty, but not shared much |
| Generic "how an F1 car works, 3D" uploads in 2026 | 10-230 views: oversaturated, no angle |

@wilfratf1 (32.5K likes on the safety-car Reel): one topic per Reel, a small label plus one huge fact per shot, realistic close-ups.

## Rules the agent follows
1. **Hook = one question, then the number** (`reel3d/script.py` HOOK_QUESTIONS; explained topics open with a question).
2. **Weekly "F1 Explained" Reel** (`explained.py`, Wednesdays 8 PM IST): the agent researches the week's headlines, picks the rule/tech topic being talked about, and quotes the latest headline with credit.
3. **The 3D subject matches the post** (podium, start lights, helmets, trophy, tyre, 3D numbers, wing) and is made in Blender.
4. **Comparisons over lists:** head-to-heads and 3D bars that show the gap.
5. **End on a debate question:** comments drive reach.
6. **Facts only from data or verified sources:** explained topics list their sources; news needs 2+ outlets.
7. **Avoid:** generic "how an F1 car works" content, pure eye-candy without a point, and any F1 or broadcast footage.

## Ideas for later
- Rebuild real race moments from lap data (position battles as 3D cars or bars).
- 2026 vs 2027 and champion vs teammate comparison series.
