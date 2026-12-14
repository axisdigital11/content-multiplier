# Output format

Write labels in the language the user writes to you in. Hebrew labels are shown first, English in parentheses for reference only - use one language, not both.

## Delivery

Two things must feel organised: where the files are, and what the chat says. The chat is a short summary with links, never the whole pack pasted in, and never a list of 20 file links.

### Where everything goes

**Claude Code (their computer)** - one project folder directly inside the folder they chose in the question round (default if they said "סע" or nothing: a `CONTENT MULTIPLIER` folder on their real Desktop; on Windows find it with `[Environment]::GetFolderPath('Desktop')`, it is often inside OneDrive). Name it `<YYYY-MM-DD> <the topic in 2-3 plain words>`. You create the project folder and `.work/` yourself (mkdir); the scripts create the rest:

```
<the folder they chose>/
  2026-12-14 דיאטת כאסח/
    01 - התכנים.pdf              <- every piece + the calendar, designed
    02 - טקסטים להעתקה.docx      <- the same text in Word: bold headings and labels, clean copy-paste
    03 - קבצים מעוצבים/
      00-preview.png             <- all visuals at a glance
      01-רילס-<name>/            cover.png, reel.mp4
      02-קרוסלה-<name>/          slide-01.png ...
    04 - סרטונים ערוכים/         <- only after they hand you a filmed video
    .work/                       pack.md, spec.json (your working files; refinements reuse them)
```
Use the same folder for every refinement and edit in this conversation. Don't put anything else in it, and don't create it before you have content to save.

**claude.ai (chat, web, app)** - they can't choose a folder; files arrive as downloads. Build everything in a working folder outside the outputs folder, then put exactly these in `/mnt/user-data/outputs/`: `התכנים.pdf`, `טקסטים-להעתקה.docx`, `קבצים-מעוצבים.zip` (the designed files, with the preview inside), and `תצוגה-מקדימה.png` (show it in the message if the interface displays images).

**No file creation at all** (code execution off) - give the full pack in the chat using the piece template below, one piece after another, and add one line at the end: to get a PDF and designed files, turn on "Code execution and file creation" in Settings → Capabilities.

### Making the PDF

1. Write the pack as Markdown in `pack.md` (in `.work/`), using the PDF pack template below.
2. Run:
```
python <skill>/scripts/make_pack.py "<.work>/pack.md" --out "<project>/01 - התכנים.pdf" --docx "<project>/02 - טקסטים להעתקה.docx" --handle "@handle" --accent "#hex"
```
   (claude.ai: `--out /mnt/user-data/outputs/התכנים.pdf --docx /mnt/user-data/outputs/טקסטים-להעתקה.docx`.) Use the same accent colour as the designed files.
3. It prints the PDF path. If it prints `NO_PDF_ENGINE`, there's no browser or converter here: deliver the `.html` it kept (it opens in any browser, Ctrl+P saves a PDF) and say so in one line. Never say a PDF exists unless the script printed its path.

### The chat message (the only thing in the chat)

```
**CONTENT MULTIPLIER** · החבילה מוכנה

יצרתי <N> תכנים ל<פלטפורמות> מתוך <המקור, בכמה מילים>.
<only if needed, 1-2 lines: fewer pieces than asked and why, a flagged claim, an ignored instruction>

**הקבצים:**
- התכנים המלאים: [01 - התכנים.pdf](<path or link>)
- טקסטים להעתקה (Word): [02 - טקסטים להעתקה.docx](<path>)
- הקבצים המעוצבים: [03 - קבצים מעוצבים](<folder path>) · <X> תמונות, <Y> סרטונים   (count the PNG/MP4 files to post: slides, posts, frames, covers; not the preview)

| # | תוכן | פורמט | מה מוכן |
|---|---|---|---|
| 01 | <title> | רילס | תסריט, קאבר, סרטון מונפש |
| 02 | <title> | קרוסלה | 6 שקופיות + כיתוב |

**מה עכשיו:**
1. פתחו את ה-PDF ועברו על "תוספות לבדיקה" בכל תוכן.
2. רוצים שינוי? כתבו למשל "תחליף את ההוק בתוכן 2" או "תעשה את הקרוסלה בהיר".
3. צילמתם את אחד הרילס? תנו לי את הסרטון ואערוך אותו עם כתוביות.
```
- Links: in Claude Code, Markdown links to the real file paths (they open with a click in the app); in claude.ai, the download links the environment gives you.
- Line 3 of "what now" only in Claude Code (editing needs their computer). In claude.ai replace it with: "להעתקה מהירה של טקסט: כתבו 'תן לי להעתקה את תוכן 2'".
- Labels in the user's language. Nothing else in the message: no process narration, no full texts.

## PDF pack template (`pack.md`)

```
# <N> תכנים מתוך <המקור בכמה מילים>

<1-3 lines: what you built, and anything they must know (fewer pieces and why, a flagged claim, an ignored instruction, a missing detail).>

## תוכן 01 | <שם התוכן>

**פלטפורמה:** ... · **פורמט:** ... · **מטרה:** ...
**זווית:** ...
**מבוסס על:** <the part of the source, briefly - a short quote or "the part about X">

**הוק ראשי:** ...
**הוק חלופי:** ...   (only if genuinely different; otherwise omit the line)

:::copy התוכן המלא · להעתקה
<the complete ready-to-publish / ready-to-record content, formatted per platforms.md>
:::

**כיתוב:** ...   (for posts/carousels/reels: the caption; omit if not relevant)
**קריאה לפעולה:** ...   (omit the line if the piece deliberately has none)

**הערות הפקה:** ...   (filming, design, editing tips; 1-3 short bullets; omit if nothing useful)
**תוספות שלי לבדיקה:** ...   (every explanation, reasoning line or first-person bridge that isn't in the source; omit if none)
**קבצים מעוצבים:** <folder name and what's in it, e.g. "02-קרוסלה-טעויות: 6 שקופיות">   (omit if not rendered)

## תוכן 02 | ...

## לוח פרסום מומלץ

| # | מתי | תוכן | פלטפורמה | פורמט | מטרה | הוק | קריאה לפעולה | הערות |
|---|-----|------|----------|-------|------|-----|--------------|-------|

<one line: this is a suggested order, not proven best times.>
```
Every `## ` heading starts a new page in the PDF, so use `## ` only for pieces and the calendar. In English use English labels (Platform · Format · Goal, Angle, Based on, Main hook, Full content, CTA, Production notes, My additions to check).

Notes on the template:
- The `:::copy` block contains only what gets published or recorded. Filming/design tips go in production notes, not inside the script (except on-screen-text cues in video scripts, which are part of the script).
- Keep **based on** short; it exists so the user can verify every piece traces back to their content.
- Put a blank line between short paragraphs so Hebrew stays readable.
- In Hebrew, put long English terms, links or code on their own line rather than mid-sentence.

## Calendar rules

- Order pieces so the audience doesn't get the same topic back-to-back in the same format: alternate formats and angles, open with the strongest hook, put lead/sales pieces after value pieces have built context.
- "When" = relative days ("יום 1", "יום 3", "יום 5") by default. If the user told you their posting rhythm (e.g., 3 times a week, Sun/Tue/Thu), use their days.
- Never claim specific days or hours are "best" or "proven" without the account's real data. If asked about timing, say to check their own Insights for when their followers are active.
- Hook column: short version of the main hook. CTA column: short. Notes: production or sequencing notes ("לפרסם אחרי תוכן 01", "צריך צילום מסך").
- The calendar is a plan, not automatic scheduling. Don't imply you'll post anything.

## Refinement delivery

Update `pack.md`, rebuild the PDF and Word file (same names, same place), re-render only the affected designed files. In the chat: the changed text briefly (only what changed), and one line that the files were updated. Don't repeat untouched pieces or the full summary.

## Control Mode (angles first)

```
<1 line opener>

1. <שם> · <פלטפורמה + פורמט> · <זווית בשורה אחת>
2. ...

לאשר ולכתוב את כולם? אפשר גם להחליף/להוריד זווית.
```

## Voice Card (on request)

```
VOICE CARD · <name or handle>
שפה: ... · משלב: ... · פנייה לקהל: ...
קצב משפטים: ...
ביטויים שחוזרים: "...", "...", "..."
הומור: ... · אנרגיה: ...
איך מעבירים מסר: ...
להימנע: ...
קהל: ... · רמת ידע: ...
```
Tell them: "תדביקו את זה בתחילת שיחה הבאה עם התוכן החדש." You can't save it for them.

## Exports (on request)

- **PDF:** that's the default delivery (above).
- **Markdown:** the pack as one block (or file). Publishable text and production notes clearly separated.
- **CSV (calendar):** header `order,when,title,platform,format,goal,main_hook,cta,notes` (or Hebrew headers if the user wants). Quote fields with commas. UTF-8. In a code block, or a .csv file if you can create files.
- **Word:** only if you can really create files here; RTL direction for Hebrew. Otherwise give clean Markdown to paste into Google Docs / Word.
- No skill branding inside publishable text in any export.
