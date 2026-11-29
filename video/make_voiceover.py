"""Generate the demo narration MP3 with free Microsoft Edge TTS.

    python video/make_voiceover.py

Requires: pip install edge-tts (already in requirements-dev or the venv).
Edit video/narration.txt to change the script, then re-run.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts

HERE = Path(__file__).resolve().parent
VOICE = "en-US-AvaNeural"
RATE = "-8%"  # slightly slower so the viewer can read the screen


async def main() -> None:
    text = (HERE / "narration.txt").read_text(encoding="utf-8")
    out = HERE / "narration.mp3"
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(out))
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")
    print(f"voice: {VOICE}, rate: {RATE}")


if __name__ == "__main__":
    asyncio.run(main())
