# OBS Studio quick setup for the TradeGuard demo

OBS Studio 33 is installed. Goal: a clean 1080p MP4 of the real dashboard with
the narration mixed in, no watermark.

## First-time setup (one time only)

1. Open **OBS Studio**. If the Auto-Configuration Wizard appears, choose
   **Optimize for recording** → **Apply**.
2. **Settings → Output**
   - Output Mode: **Simple**
   - Recording Format: **mp4**
   - Quality: **High Quality Recording** (or "Indistinguishable Quality" if disk allows)
   - Encoder: **NVENC H.264** if you have an NVIDIA card, otherwise **x264**
3. **Settings → Video**
   - Base (Canvas) Resolution: **1920x1080**
   - Output (Scaled) Resolution: **1920x1080**
   - FPS: **30**
4. **Settings → Output → Recording Path**: set it to
   `C:\Users\user\Documents\Default Project\tradeguard\video`
5. **Settings → Audio**: set sample rate to 48 kHz; disable any unused mic/Desktop
   Audio devices you don't want in the recording.

## Add the screen

6. In **Sources**, click **+** → **Window Capture** → name it `Dashboard` →
   select your browser window showing `http://localhost:8501`.
   - If Window Capture fails, use **Display Capture** instead.
7. Make the browser full screen with **F11** and set zoom to 100% (**Ctrl+0**).
   Hide the bookmarks bar with **Ctrl+Shift+B**.

## Add the narration (clean, no speaker bleed)

8. In **Sources**, click **+** → **Media Source** → name it `Narration` →
   uncheck **Loop** → browse to
   `C:\Users\user\Documents\Default Project\tradeguard\video\narration.mp3`.
9. Right-click the Narration source → **Stop**, so it doesn't play before you record.
10. In the Audio Mixer, confirm the Narration source has a working audio meter,
    and mute your microphone to avoid room noise.

## Record

11. Click **Start Recording**.
12. Right-click the Narration source → **Play** (or **Restart**) to start the voiceover.
13. Follow `SCRIPT.md`. Move the mouse deliberately and pause after clicks.
14. When the narration ends and the closing shot is on screen, click **Stop Recording**.
15. Open the resulting MP4 and check: duration ≤ 3:00, audio audible, no watermark.

## If the audio sync is awkward

Record the screen silently (mute/delete the Narration source), then add
`narration.mp3` as a music track in **Clipchamp** (built into Windows) or the
Photos app, and line it up with the first scene. This is often easier than
playing it live in OBS.

## Files you have

| File | Purpose |
| --- | --- |
| `SCRIPT.md` | timed shot list |
| `narration.txt` | the words the voice says (2:13 at current settings) |
| `narration.mp3` | ready-to-use AI voiceover |
| `make_voiceover.py` | regenerates the MP3 after you edit `narration.txt` |
