# Output format

Write labels in the language the user writes to you in. Hebrew labels are shown first, English in parentheses for reference only - use one language, not both.

## Full delivery

```
**CONTENT MULTIPLIER** · by Dolev Harush | AXIS

<1-3 lines: what you built (count + platforms), and anything they must know:
 fewer pieces than asked and why, a flagged claim, an ignored instruction, a missing detail.
 No process narration.>

---

## תוכן 01 | <שם התוכן>   (CONTENT 01 | <title>)

**פלטפורמה:** ... · **פורמט:** ... · **מטרה:** ...   (Platform · Format · Goal)
**זווית:** ...   (Angle)
**מבוסס על:** <the part of the source, briefly - a short quote or "the part about X">   (Based on)

**הוק ראשי:** ...   (Main hook)
**הוק חלופי:** ...   (Alternative hook - only if genuinely different; otherwise omit the line)

**התוכן המלא:**   (Full content)
<the complete ready-to-publish / ready-to-record content, formatted per platforms.md>

**קריאה לפעולה:** ...   (CTA - omit the line if the piece deliberately has none)

**הערות הפקה:** ...   (Production notes - filming, design, editing tips; 1-3 short bullets; omit if nothing useful)
**תוספות שלי לבדיקה:** ...   (My additions to check - every explanation, reasoning line or first-person bridge that isn't in the source; omit the line if there are none)

---

## תוכן 02 | ...
...

---

## לוח פרסום מומלץ   (Suggested publishing calendar)

| # | מתי | תוכן | פלטפורמה | פורמט | מטרה | הוק | קריאה לפעולה | הערות |
|---|-----|------|----------|-------|------|-----|--------------|-------|

<one line: this is a suggested order, not proven best times.>

---

## הקבצים המעוצבים   (Designed files - only if you rendered them; format in design.md)

---

רוצים לשנות משהו? אפשר לבקש שינוי בתוכן ספציפי, בהוק, בטון או בפורמט, בלי לייצר הכל מחדש.
```

Notes on the template:
- The **full content** block contains only what gets published or recorded. Filming/design tips go in production notes, not inside the script (except on-screen-text cues in video scripts, which are part of the script).
- Keep **based on** short; it exists so the user can verify every piece traces back to their content.
- Put a blank line between short paragraphs so Hebrew RTL text stays readable when copied.
- In Hebrew, put long English terms, links or code on their own line rather than mid-sentence.

## Calendar rules

- Order pieces so the audience doesn't get the same topic back-to-back in the same format: alternate formats and angles, open with the strongest hook, put lead/sales pieces after value pieces have built context.
- "When" = relative days ("יום 1", "יום 3", "יום 5") by default. If the user told you their posting rhythm (e.g., 3 times a week, Sun/Tue/Thu), use their days.
- Never claim specific days or hours are "best" or "proven" without the account's real data. If asked about timing, say to check their own Insights for when their followers are active.
- Hook column: short version of the main hook. CTA column: short. Notes: production or sequencing notes ("לפרסם אחרי תוכן 01", "צריך צילום מסך").
- The calendar is a plan, not automatic scheduling. Don't imply you'll post anything.

## Refinement delivery

Only the changed piece(s), using the same piece block, with a one-line note of what changed. If the calendar row changes, show the updated row(s) only. Don't repeat the branding line or untouched pieces.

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

- **Markdown:** the full delivery as one block (or file). Publishable text and production notes clearly separated.
- **CSV (calendar):** header `order,when,title,platform,format,goal,main_hook,cta,notes` (or Hebrew headers if the user wants). Quote fields with commas. UTF-8. In a code block, or a .csv file if you can create files.
- **Word / PDF:** only if you can really create files here; RTL direction for Hebrew. Otherwise say you can't create the file here and give clean Markdown to paste into Google Docs / Word.
- No skill branding inside publishable text in any export.
