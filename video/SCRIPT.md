# Demo video storyboard (≤ 3 minutes)

Organizer limit: **3 minutes**. Target **2:50–2:55**.

The story: *honest traders pass, suspicious deals get explained with evidence,
and every decision is replayable from the ledger.*

## Audio

`narration.mp3` is **2:22** long (Edge TTS, `en-US-AvaNeural`, rate −8%).
That leaves roughly **35–38 seconds of silent screen time** for clicks,
scrolling and transitions. Play the narration and let the screen action breathe
between sections — do not rush.

If you change the script: edit `narration.txt`, run `python video/make_voiceover.py`,
and re-check the length with `mutagen`.

| Target time | Scene | What to show while the narration plays |
| --- | --- | --- |
| 0:00–0:15 | Title | "TradeGuard — an AI-agent company that checks import/export deals for money laundering hidden in paperwork." One sentence on the human board. |
| 0:15–0:35 | Architecture | Show the folder tree / `README.md`. Five roles + written policy + permission checks + append-only ledger. Say "no model calls in the detection path." |
| 0:35–1:05 | Company page | 600 deals, KPI cards, outcome bar chart. Point at truth comparison: 100% accuracy, 120/120 catches, **0 hard-negative false positives**. |
| 1:05–1:35 | Deals page | Search "steel". Filter outcome → `escalate`. Open a deal. Show parties, documents, then expand **Rule-by-rule evidence**. Note the email is untrusted evidence. |
| 1:35–1:55 | Escalations page | Pick a case, show why it went to the board and the exact rule that fired (shared owner). |
| 1:55–2:15 | Ledger explorer | Filter `decision.made`, click a row, show the full JSON: outcome, evidence, provenance, cost. |
| 2:15–2:40 | Benchmark | Run `python -m harness.runner`. Highlight `catches: 120`, `false_positives: 0`, `hard_negative_false_positives: 0`. |
| 2:40–2:55 | Close | "No external models or datasets. Next step: the same harness on the organizers' unseen packs." |

## Recording tips

- Record at **1920×1080**, browser zoom 100%, hide bookmarks bar (`Ctrl+Shift+B`).
- Close unrelated tabs and notifications; put the browser in full screen (`F11`).
- Move the mouse deliberately, pause ~1 second after each click so the viewer can read.
- Speak/sync slowly — the MP3 is already slowed 8% for readability.
- If editing, trim dead air rather than speeding up the whole clip.
- Export **MP4, H.264, 1080p**, and check the final duration before submitting.
