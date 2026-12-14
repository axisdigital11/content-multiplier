# Design: turning the written pack into finished creatives

The pack isn't only text. Wherever you can run code, the visual pieces leave this conversation as finished files ready to upload:

| Piece in the pack | What you render | Files |
|---|---|---|
| Instagram / LinkedIn carousel | every slide, designed | `slide-01.png` ... 1080x1350 |
| Instagram feed post (single image) | one designed image (quote / statement / stat / tip) | `post.png` 1080x1350 |
| Story sequence | every frame, with room left for the stickers | `frame-01.png` ... 1080x1920 |
| Reel / TikTok / Shorts script | (a) a cover for the version they film, and (b) a ready text-animated version they can upload as-is, without filming | `cover.png` + `reel.mp4` 1080x1920 |
| Text post, thread, newsletter | nothing by default. A quote card on request | - |

Be honest about what the video is: a kinetic-typography reel (words animate on a designed background, no music, no face). It's a real, popular format and it's ready to post, but it isn't a filmed video of them, and you can't make one. Music: they add a trending sound inside Instagram/TikTok, which also helps reach.

## Can you render here?

- **claude.ai (chat, web, app) with code execution on:** yes. Run the script with Python (Pillow is already there). For the MP4, ffmpeg is needed: if `ffmpeg` isn't found, run `pip install imageio-ffmpeg` (the script picks it up automatically). Render into a working folder outside the outputs folder (for example `/tmp/cm/creatives`), then copy only `creatives.zip` → `/mnt/user-data/outputs/קבצים-מעוצבים.zip` and `preview.png` → `/mnt/user-data/outputs/תצוגה-מקדימה.png`, so the user gets two downloads, not twenty.
- **Claude Code (their computer):** check quietly for `python` (or `python3`/`py`) with Pillow (`python -c "import PIL"`) and for `ffmpeg`. Missing Pillow: `pip install pillow`. Missing Python or ffmpeg: ask once, in one line, before installing anything (Windows: `winget install Python.Python.3.12` / `winget install Gyan.FFmpeg`; Mac: `brew install python ffmpeg`). If they decline, render what you can (PNG needs only Python + Pillow) and say what was skipped. Save into the project folder from `references/output-format.md` ("Where everything goes"): `--out "<project>/03 - קבצים מעוצבים" --tidy`, with `spec.json` kept in `<project>/.work/`. `--tidy` leaves only the images, videos and `00-preview.png` there.
- **No code execution at all:** deliver the written pack only and tell them in one line: to get designed files, turn on "Code execution and file creation" in Settings → Capabilities (claude.ai) and ask again.

Never say files were created unless the script actually ran and listed them.

## How to render

1. Write a spec file `spec.json` (format below) from the pack you just wrote. Carousel, post and story images use the exact text from the pack. Reel scenes are the script's on-screen text, condensed from what's said where needed: same meaning, same numbers (copied exactly), qualifiers kept, nothing new. Images are publishable text, so every integrity rule applies to them.
2. Run:
   ```
   python <skill-folder>/scripts/make_creatives.py spec.json --out <output-folder>
   ```
   It prints every file, writes `preview.png` (all pieces on one sheet), `creatives.zip` (everything), and any WARNINGS.
3. Fix every warning that asks for a change before delivering. "too long for the slide" means shorten the text in the spec (and in the written pack, so they still match) and run again. Warnings that say "no action needed" are informational.
4. If you can view images, open `preview.png` and check: text readable at phone size, nothing cut off, accent words make sense, no slide that's a wall of text. Fix and re-render if needed.
5. Rendering a 20-second reel takes roughly 10-60 seconds. Render pieces in one run.

## Spec format

```json
{
  "brand": {"handle": "@their.handle", "logo": null},
  "theme": {"style": "dark", "accent": "#FFC53D", "highlight": "color"},
  "pieces": [
    {"id": "01-carousel", "format": "carousel", "slides": [
      {"layout": "cover", "kicker": "short label", "title": "Hook with *one accent phrase*", "subtitle": "optional line"},
      {"layout": "point", "number": "01", "title": "Point title", "body": "2-3 short sentences."},
      {"layout": "list", "number": "02", "title": "List title", "items": ["short item", "short item", "short item"]},
      {"layout": "quote", "text": "A line they actually said", "author": "name (optional)"},
      {"layout": "stat", "value": "73%", "label": "what the number means", "note": "source line"},
      {"layout": "cta", "title": "Payoff / question", "body": "optional line", "keyword": "WORD", "action": "Comment the word"}
    ]},
    {"id": "02-post", "format": "post", "slides": [{"layout": "quote", "text": "..."}]},
    {"id": "03-story", "format": "story", "slides": [{"layout": "cover", "title": "..."}, {"layout": "cta", "title": "...", "keyword": "WORD", "action": "..."}]},
    {"id": "04-reel", "format": "reel",
     "scenes": [{"text": "the hook, as on-screen text"}, {"text": "next beat"}, {"text": "next beat"}],
     "cta": {"keyword": "WORD", "action": "Comment the word"}}
  ]
}
```

- `id`: the pack number, format and 1-2 words in the user's language, so the folders read clearly and match the PDF (`01-רילס-דיאטה`, `02-קרוסלה-טעויות`, or `01-reel-diet` in English).
- `format`: `carousel` | `post` | `story` | `reel`. Optional per slide `"size": "1:1"` for square.
- Layouts: `cover` (hook slide; on carousels it adds the swipe cue), `point` (number + title + body), `list` (title + 2-5 items), `quote`, `stat` (only with a number from the source), `cta`.
- `*word*` marks accent words (accent colour, or a marker box with `"highlight": "marker"`). Use it on 1-3 words per slide: the words that carry the punch. Never on a whole sentence.
- `cta.keyword`: only when the piece really uses a comment-keyword CTA (ManyChat etc.) and the user has that set up or asked for it. Otherwise use a `cta` slide with `action` (e.g. "שמרו את הפוסט") and no keyword.
- Reels: the last scene's `text` is the CTA line itself. The reel-level `cta` object only adds the keyword box under it (`keyword` + `action`), so use it only with a keyword, and don't repeat the CTA text in it.
- Direction (RTL/LTR) is detected from the text. Hebrew, English and mixed text render correctly. Emoji are removed from images automatically (they don't render reliably), so keep them out of slide text and use them in the caption instead.
- `brand.logo`: a path to a PNG they gave you (transparent works best). It replaces the handle at the top.

## Writing for the image (not the caption)

Slides are read in about 2 seconds each on a phone. The written pack's carousel text should already be short; on the images:
- Cover title: up to ~10 words. It's the hook, so make it the strongest line in the piece.
- Point title: up to ~7 words. Body: up to ~30 words, 2-3 short sentences.
- List items: 2-5 items, each up to ~8 words.
- Reel scenes: one idea per scene, about 10 words each (a few more is fine if it renders without warnings); 4-7 scenes (about 15-35 seconds). The first scene is the hook and is on screen from the first frame. Then the beats in the script's order. If there's a CTA, it's the last scene.
- Story frames: one message per frame (any layout; stories get no swipe cue, they're tapped); frames that need a poll/question/link sticker should have a short title only, since the sticker goes in the empty space (tell them in the notes which sticker goes where).
- 6-10 slides is a good carousel. Last slide is the CTA.

## Choosing the look

- Use what they told you: handle, brand colour (hex, or a colour name you convert), logo, "light/dark".
- Nothing given: `dark` with the default gold accent works for most creators. `light` suits soft, lifestyle, wellness, food, parenting. `bold` (a strong brand colour as the background) suits loud, energetic, sales-y accounts. If you know their brand colour, `bold` with `"accent": "<their colour>"` makes it the background; the script then picks the highlight colour (or a marker box) by itself, which is expected.
- Keep one theme for the whole pack so their feed looks consistent.
- Don't ask about design if they said "סע" or gave no time; pick, render, and offer the change in one line ("רוצים בצבעי המותג? שלחו קוד צבע או לוגו ואעצב מחדש").

## Delivering the files

Files go where `references/output-format.md` ("Delivery") says, and the chat message there lists them: in Claude Code the folder link with the counts, in claude.ai the ZIP and the preview. Don't list every file in the chat. On refinement ("change slide 3", "make it light"), update the spec, re-render only that piece (`--only <id>`, or the whole spec for a theme change) into the same folder, and say in one line which files changed.
