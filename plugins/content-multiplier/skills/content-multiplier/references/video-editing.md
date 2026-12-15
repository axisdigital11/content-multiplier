# Editing a video the creator filmed

The pack gives them reel scripts. When they film one and hand you the raw video, you finish it to a pro level: jump cuts on the pauses, camera punch-ins and zoom-outs on every cut, word-by-word captions with the key words highlighted, animated graphics that show what they're saying (highlight boxes, chips, chapter labels, full-screen list / number / statement / chart cards), a moment of emphasis on the strongest line, sound effects, levelled voice, and an end card. Output: one ready video (1080x1920) + its cover, saved in the project folder under `04 - סרטונים ערוכים/` (see `references/output-format.md`).

## Where it works

- **Claude Code (their computer): yes.** It runs locally with `scripts/edit_video.py`, free, and the video never leaves the computer. Sound effects are generated in code (no sound files, no licences).
- **claude.ai (chat, web, app): no.** Video files can't be uploaded there. Say so in one line and point to the options in `references/upgrades.md` (CapCut's auto captions is the free one), or to Claude Code.

Never pretend you edited, watched or listened to a video you didn't process with the script.

## What it needs (check quietly, ask once before installing anything)

- Python + Pillow (same as the design step).
- ffmpeg with the whisper filter (Windows: `winget install Gyan.FFmpeg`; Mac: `brew install ffmpeg whisper.cpp`, the script uses `whisper-cli` there).
- The transcription model, same one as `references/local-transcription.md` (`~/.cache/whisper-models/ivrit-large-v3-turbo.bin`, 1.6GB, one-time). If it's missing, offer the download exactly as that file describes. For a language other than Hebrew, a general whisper model works (`--model` + `--lang en`).

## Steps

### 1. Prepare (cuts the pauses, 9:16, word-by-word transcription)
```
python <skill>/scripts/edit_video.py prepare "<raw video>" --work "<project>/.work/edit-<name>"
```
Options: `--no-cut` (keep the pauses, for slow/emotional videos), `--min-silence 0.6` (cut less), `--noise -30` (noisy room), `--lang en`. A horizontal video gets a blurred 9:16 background with the full frame in the middle.
It writes `captions.srt` (short lines with times), `words.json` (every word's timing) and `info.json` (how much was cut).

### 2. Fix the captions
Open `<work>/captions.srt`. Misheard words are normal in automatic transcription. Fix them using what you know: the script they filmed from, the source content, names and numbers from the conversation. Change only the words, never the timings. Remove a word that was cut off mid-way or repeated by mistake ("של מ..." → "של"). Keep their exact wording and slang. Don't "improve" what they said. If you're not sure about a word that matters (a name, a number), ask instead of guessing.

### 3. Write the edit plan: `<work>/plan.json`
This is where the edit becomes great. Read the corrected captions with their times and decide what the viewer should SEE at each moment. All times are seconds on the edited video (the times in `captions.srt`). Base every graphic on what they actually say at that moment. Never add claims, numbers or words they didn't say.

The elements (use what fits the video, skip the rest):

| key | what it is | when to use it |
|---|---|---|
| `hook` | the opening title, word by word, with a dark band; a leading number shows huge | always: the hook from the pack's script, or their first sentence, short (up to ~9 words), `*stars*` on 1-2 words |
| `keywords` | words that light up in the accent colour in the captions, wherever they're said | 8-20 words: the topic words, strong verbs, numbers, emotional words |
| `punch` | a dark box with a big statement mid-screen | the 6-12 strongest phrases, 2-4 words each, one at a time, 1-2.5 s |
| `chips` | small labels with icons that pop in at the side, one by one | when they list things ("ליווי, שירותים, מענה") |
| `chapters` | a pill under the captions: "01 מקצועיות" | when the video has parts (tips, steps, "1, 2, 3"), or sections ("מי אני") |
| `cards` | full-screen cut-aways (they cover the camera) | 3-5 per minute of video, on the moments a picture explains best |
| `lower` | name tag with a line | when they introduce themselves |
| `emphasis` | the picture turns black-and-white for a moment (no screen shakes: they look cheap) | 1-2 times: the hardest-hitting line ("הוא לא קיים") |
| `end_card` | name, a line, and a "+ עקבו" button that a cursor clicks and turns into "עוקבים ✓" | always, unless they say no |
| `cover` | the cover image: `{"text": "...", "at": 0.2}` | optional: by default the cover uses the hook text and a calm moment (see step 6) |

Card types:
- `list`: title + rows that slide in at the moment each item is said (up to 6), optional icon per row.
- `number`: a huge number on dark, then a word ("03" + "מכירות"). Great for "שלוש, זה מכירות".
- `statement`: one big sentence with a small kicker above. For the core message.
- `bars`: a chart with growing bars + an optional big line ("מאות אלפי ₪ בחודש"). Only for numbers or sizes they actually said; the bar heights show order, not invented data.

Icons (chips, list rows): `check`, `x`, `plus`, `star`, `search`, `heart`, `arrow`, `clock`, `people`, `chart`, `money`, `book`, `bulb`, `dot`.

Example (shortened, from a real 70-second reel):
```json
{
  "hook": {"text": "3 מרכיבים שלדעתי כל עסק *חייב* כדי *להצליח*"},
  "keywords": ["מקצועיות", "שיווק", "מכירות", "חייב", "קיים", "המחזור", "לעולם"],
  "cards": [
    {"type": "list", "at": 5.38, "end": 8.19, "title": "3 מרכיבים שכל עסק חייב",
     "items": [[5.45, "מקצועיות", "star"], [6.36, "שיווק", "people"], [6.83, "מכירות", "chart"]]},
    {"type": "number", "at": 26.0, "end": 27.27, "number": "03", "text": "מכירות", "text_at": 26.4},
    {"type": "statement", "at": 31.2, "end": 36.3, "kicker": "מי שיודע למכור", "text": "מגדיל את *המחזור*"},
    {"type": "bars", "at": 45.7, "end": 51.4, "captions": true, "title": "ניהלתי *עשרות לקוחות*",
     "bars": [[47.1, "קטנים", 0.32], [47.5, "בינוניים", 0.6], [48.4, "גדולים", 1]],
     "big": {"at": 49.9, "text": "מאות אלפי ₪", "small": "בחודש"}}
  ],
  "punch": [{"at": 8.3, "end": 9.96, "text": "שירות *מקצועי*"}, {"at": 23.6, "end": 26.0, "text": "הוא *לא קיים*"}],
  "chips": [{"end": 16.0, "items": [[10.9, "ליווי", "check"], [11.96, "שירותים", "check"], [12.9, "מענה", "check"]]}],
  "chapters": [{"at": 8.2, "end": 16.4, "num": "01", "text": "מקצועיות"}, {"at": 36.3, "end": 59.2, "text": "מי אני"}],
  "lower": [{"at": 36.45, "end": 38.05, "text": "דולב הרוש"}],
  "emphasis": [{"at": 24.92, "end": 26.0}],
  "end_card": {"name": "דולב הרוש", "sub": "עוד תוכן לבעלי עסקים"}
}
```

Rules of good taste (this is what makes it look edited by a person, not a template):
- Something changes on screen every 2-4 seconds, but never two big things at once. A card and a punch box never overlap; a chip group and a punch box can.
- Start each graphic on the word it shows (`at` = the start time of that word in `captions.srt`), end it when the thought ends.
- While a card is up, the captions hide (set `"captions": true` on a card only when the speech there adds something the card doesn't show).
- The first 3 seconds decide everything: the hook must be on screen from the first frame.
- Leave the face visible most of the time. Cards are short cut-aways (1.5-6 s), not the main show.
- Texts on graphics are short and in their words. Hebrew stays Hebrew; numbers as digits.
- Optional keys: `"zoom": false` (no camera moves, e.g. a calm/emotional video), `"sfx": false` (no sound effects), `"sfx": [[12.3, "riser"]]` to add a sound (pop, click, click-soft, whoosh, whoosh-short, impact, chime, riser, sparkle). Graphics already get matching sounds automatically.

Built-in taste you don't need to set: scenes change with a soft ~0.3 s fade, never a white flash or a hard jump; when one card follows another, the new one fades in over the old one so the camera never peeks in between. No series numbering ("02 / 09") unless they say the video is part of a series.

### 4. Check before rendering (fast)
```
python <skill>/scripts/edit_video.py render --work "<work>" --accent "#hex" --frames 1.5,6,9,24,48
```
Saves stills of those moments to `<work>/snaps/`, plus the cover as `snaps/cover.png` (a few seconds, no full render). If you can view images, look at them: text readable, nothing cut off, nothing covering the face or the bottom app buttons, the right graphic at the right moment. Fix the plan and check again.

### 5. Render
```
python <skill>/scripts/edit_video.py render --work "<work>" --out "<project>/04 - סרטונים ערוכים/<name>.mp4" --style dark --accent "#hex" --handle "@handle"
```
- `--style dark|light|bold` and `--accent #hex`: same look as the pack's designed files.
- `--captions-style box`: captions on a dark box (better on very busy backgrounds).
- `--name` / `--handle`: the end card, if the plan has no `end_card`.
- About 1.5-2 minutes of rendering per minute of video. It prints what went in (camera moves, cards, sounds) and any warning.

The voice is levelled to Instagram's loudness (-14 LUFS) and the sounds sit under it.

If they gave a video without a pack from this conversation, ask once where to save (same default as the pack: a `CONTENT MULTIPLIER` folder on the Desktop) and make a project folder the same way.

### 6. Deliver (short)
A link to the video and its cover (`<name> - קאבר.png`, or `<name> - cover.png` in English), one line on what was done ("חתכתי 6 שניות של שקטים, 14 הנפשות, 4 כרטיסים, אפקטים קוליים"), and what they still add in the app: music / a trending sound (keep it low under the voice), and the cover choice. Mention that captions came from automatic transcription and were checked, and list any word you weren't sure about.

Every edited video ships with its cover, made automatically after the render: a real, sharp frame (2160x3840) from a calm moment where the mouth is closed, before the first word, after the last, or the longest pause, never a mid-word or forced-smile frame, because those look fake. The text sits on the body with a soft shade from below: a big first line (a number in gold), then up to two smaller lines with key words in gold, all inside Instagram's 4:5 grid crop. Look at it before you deliver. If the face looks odd, pick another calm moment with `"cover": {"at": <seconds>}` in the plan and render again; to change the words, `"cover": {"text": "..."}`.

Offer one round of changes in plain words ("תוריד את הכרטיס של הגרף", "יותר זום", "בלי אפקטים קוליים"): change the plan, check frames, render again.

## What it doesn't do

No B-roll footage, no music, no colour grading, no face or voice changes, no lip-sync, no AI-generated footage. For those, see `references/upgrades.md`.
