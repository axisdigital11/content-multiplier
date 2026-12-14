# Auto-editing a video the creator filmed

The pack gives them reel scripts. When they film one and hand you the raw video, you can finish it: jump cuts on the pauses, animated captions in their language, and the hook as a title on the first seconds. Output: one ready video (1080x1920) + its cover, saved in the project folder under `04 - סרטונים ערוכים/` (see `references/output-format.md`).

## Where it works

- **Claude Code (their computer): yes.** It runs locally with `scripts/edit_video.py`, free, and the video never leaves the computer.
- **claude.ai (chat, web, app): no.** Video files can't be uploaded there. Say so in one line and point to the options in `references/upgrades.md` (CapCut's auto captions is the free one), or to Claude Code.

Never pretend you edited, watched or listened to a video you didn't process with the script.

## What it needs (check quietly, ask once before installing anything)

- Python + Pillow (same as the design step).
- ffmpeg with the whisper filter (Windows: `winget install Gyan.FFmpeg`; Mac: `brew install ffmpeg whisper.cpp`, the script uses `whisper-cli` there).
- The transcription model, same one as `references/local-transcription.md` (`~/.cache/whisper-models/ivrit-large-v3-turbo.bin`, 1.6GB, one-time). If it's missing, offer the download exactly as that file describes. For a language other than Hebrew, a general whisper model works (`--model` + `--lang en`).

## Steps

1. **Prepare** (cuts the pauses, makes it 9:16, transcribes):
   ```
   python <skill>/scripts/edit_video.py prepare "<raw video>" --work "<project>/.work/edit-<name>"
   ```
   Options: `--no-cut` (keep the pauses, for slow/emotional videos), `--min-silence 0.6` (cut less), `--noise -30` (noisy room), `--lang en`.
   It prints how many seconds were cut. A horizontal video gets a blurred 9:16 background with the full frame in the middle.

2. **Check the captions** in `<work>/captions.srt`. Misheard words are normal in automatic transcription. Fix them using what you know: the script they filmed from, the source content, names and numbers from the conversation. Change only the words, never the timings or the number of lines. Then mark 1-2 punch words per line with `*stars*` (they appear in the accent colour). Keep their exact wording and slang. Don't "improve" what they said.
   If you're not sure about a word that matters (a name, a number), ask instead of guessing.

3. **Render**:
   ```
   python <skill>/scripts/edit_video.py render --work "<project>/.work/edit-<name>" --out "<project>/04 - סרטונים ערוכים/<name>.mp4" --hook "<the hook>" --handle "@handle" --style dark
   ```
   - `--hook`: the main hook from the pack's script for this video (short: up to ~8 words, `*stars*` allowed). It sits at the top for the first 3 seconds (`--hook-seconds`). Leave it out if the first words they say are already the hook on screen.
   - `--style dark|light|bold` and `--accent #hex`: same look as the pack's designed files (bold + their brand colour → the hook box is in the brand colour).
   - `--captions-style box`: captions on a dark box instead of outlined text (better on busy backgrounds).
   About 30 seconds of rendering for a 45-second video.

4. If you can view images, open the cover and pull 2-3 frames to check the captions are readable and not covering the face or the bottom app buttons. Re-render if needed.

   If they gave a video without a pack from this conversation, ask once where to save (same default as the pack: a `CONTENT MULTIPLIER` folder on the Desktop) and make a project folder the same way.

5. **Deliver** (short): a link to the video and its cover (`<name>-cover.png`), the cut stats in one line ("חתכתי 6 שניות של שקטים"), and what they still add in the app: music/trending sound, and the cover choice. Mention that captions came from automatic transcription and were checked, and list any word you weren't sure about.

## What it doesn't do

No B-roll, no zooms or transitions between cuts, no music, no colour grading, no face or voice changes, no lip-sync. For those, see `references/upgrades.md`.
