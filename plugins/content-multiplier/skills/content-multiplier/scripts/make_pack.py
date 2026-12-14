#!/usr/bin/env python3
"""CONTENT MULTIPLIER - the written pack as one tidy, designed PDF (by Dolev Harush | AXIS).

  python make_pack.py pack.md --out "<folder>/01 - התכנים.pdf" [--title "..."] [--handle @x]
                              [--accent #hex] [--dir auto|rtl|ltr] [--keep-html]

pack.md is plain Markdown in the shape of references/output-format.md (PDF version):
  # / ## / ### headings      (every "## " starts a new page)
  :::copy ... :::            the text to publish/record, shown in a box that's easy to copy
  **Label:** value           field lines (hook, CTA, notes...)
  - / 1. lists, | tables |, > quotes, ``` code ```, [text](url)
  [כאן: ...]                 placeholders the creator fills in are highlighted

The PDF is made with the first engine found: Chrome / Edge / Chromium (headless), LibreOffice,
or WeasyPrint. If none exists, the HTML is kept and the script says so (it opens in any
browser: Ctrl+P -> Save as PDF). Nothing is uploaded anywhere.
"""
import argparse
import base64
import datetime
import glob
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "..", "assets", "fonts", "Heebo.ttf")


# --------------------------------------------------------------------------- markdown -> html
def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"(?<![\"'>])(https?://[^\s<]+)", r'<a href="\1">\1</a>', t)
    t = re.sub(r"\[(כאן|here|HERE|Here)(:[^\]]*)?\]", lambda m: f'<span class="ph">{m.group(0)}</span>', t)
    return t


def para(lines):
    body = "<br>".join(inline(x.strip()) for x in lines)
    cls = ' class="field"' if re.match(r"<strong>[^<]{1,40}:</strong>", body) else ""
    return f'<p dir="auto"{cls}>{body}</p>'


def md_to_html(md):
    lines = md.replace("\r\n", "\n").split("\n")
    out, i, n = [], 0, len(lines)
    buf = []

    def flush():
        if buf:
            out.append(para(buf))
            buf.clear()

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if s.startswith("```"):
            flush()
            j = i + 1
            code = []
            while j < n and not lines[j].strip().startswith("```"):
                code.append(lines[j])
                j += 1
            out.append('<pre dir="auto">' + html.escape("\n".join(code)) + "</pre>")
            i = j + 1
            continue
        if s.startswith(":::copy") or s == ":::":
            flush()
            if s == ":::":  # stray closer
                i += 1
                continue
            j = i + 1
            inner = []
            while j < n and lines[j].strip() != ":::":
                inner.append(lines[j])
                j += 1
            label = s[len(":::copy"):].strip() or COPY_LABEL
            out.append(f'<div class="copy"><div class="copy-label">{inline(label)}</div>'
                       + md_to_html("\n".join(inner)) + "</div>")
            i = j + 1
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", s)
        if m:
            flush()
            lvl = len(m.group(1))
            out.append(f'<h{lvl} dir="auto">{inline(m.group(2))}</h{lvl}>')
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", s):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if s.startswith("|"):
            flush()
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
            cells = [r for r in cells if not all(re.match(r"^:?-{2,}:?$", c or "-") for c in r)]
            if cells:
                h = "".join(f"<th>{inline(c)}</th>" for c in cells[0])
                b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in cells[1:])
                out.append(f'<table dir="auto"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>')
            continue
        if re.match(r"^([-*•]|\d+[.)])\s+", s):
            flush()
            ordered = bool(re.match(r"^\d", s))
            items = []
            while i < n and re.match(r"^([-*•]|\d+[.)])\s+", lines[i].strip()):
                items.append(re.sub(r"^([-*•]|\d+[.)])\s+", "", lines[i].strip()))
                i += 1
                while i < n and lines[i].startswith(("   ", "\t")) and lines[i].strip() \
                        and not re.match(r"^([-*•]|\d+[.)])\s+", lines[i].strip()):
                    items[-1] += "\n" + lines[i].strip()
                    i += 1
            tag = "ol" if ordered else "ul"
            out.append(f'<{tag} dir="auto">' + "".join(
                "<li>" + "<br>".join(inline(x) for x in it.split("\n")) + "</li>" for it in items) + f"</{tag}>")
            continue
        if s.startswith(">"):
            flush()
            q = []
            while i < n and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip())
                i += 1
            out.append('<blockquote dir="auto">' + "<br>".join(inline(x) for x in q) + "</blockquote>")
            continue
        if not s:
            flush()
            i += 1
            continue
        buf.append(ln)
        i += 1
    flush()
    return "\n".join(out)


COPY_LABEL = "להעתקה"


def detect_dir(text):
    he = len(re.findall(r"[֐-׿؀-ۿ]", text))
    lat = len(re.findall(r"[A-Za-z]", text))
    return "rtl" if he > lat * 0.6 else "ltr"


CSS = """
@font-face{font-family:Heebo;src:url(data:font/ttf;base64,__FONT__) format('truetype');font-weight:100 900}
@page{size:A4;margin:16mm 15mm 18mm}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-family:Heebo,Arial,sans-serif;font-size:11.2pt;line-height:1.62;color:#1c1b19;margin:0}
.cover{border-radius:14px;background:#17161a;color:#f6f4ef;padding:26px 28px 24px;margin-bottom:18px}
.brand{font-size:8.5pt;letter-spacing:.18em;font-weight:700;color:__ACC__;margin-bottom:8px}
.cover h1{font-size:25pt;line-height:1.15;margin:0 0 8px;font-weight:900;color:#fff}
.meta{font-size:10pt;color:#cfc9bd}
.toc{background:#f4f1ea;border-radius:12px;padding:14px 18px;margin:0 0 6px}
.toc b{display:block;font-size:10pt;color:#6b665e;margin-bottom:4px}
.toc ol{margin:0;padding-inline-start:20px}
.toc li{margin:2px 0}
h1{font-size:20pt;font-weight:900;margin:0 0 10px}
h2{font-size:16.5pt;font-weight:900;margin:0 0 12px;padding:10px 14px;border-radius:10px;background:#17161a;color:#fff;
   break-before:page;break-after:avoid}
h3{font-size:12.5pt;font-weight:800;margin:16px 0 6px;color:#17161a;break-after:avoid}
p{margin:0 0 9px}
p.field{margin:0 0 6px}
p.field strong:first-child{color:__ACCD__}
strong{font-weight:800}
hr{border:0;border-top:1px solid #e3ddd1;margin:14px 0}
h2+hr,hr:has(+h2),hr:last-child,hr:first-child{display:none}
.copy{break-inside:auto;border:1.5px solid __ACC__;background:__ACCL__;border-radius:12px;padding:12px 16px 4px;margin:8px 0 12px}
.copy-label{font-size:8.5pt;font-weight:800;letter-spacing:.06em;color:__ACCD__;margin-bottom:6px}
.copy p{margin:0 0 8px}
table{width:100%;border-collapse:collapse;font-size:9.4pt;margin:8px 0 12px;break-inside:auto}
th{background:#17161a;color:#fff;font-weight:700;padding:6px 7px;text-align:start}
td{border-bottom:1px solid #e3ddd1;padding:6px 7px;vertical-align:top}
tr{break-inside:avoid}
ul,ol{margin:0 0 10px;padding-inline-start:22px}
li{margin:2px 0}
blockquote{margin:8px 0;padding:6px 14px;border-inline-start:4px solid __ACC__;background:#faf8f3;border-radius:6px}
pre{font-family:Consolas,Menlo,monospace;font-size:8.6pt;background:#f4f1ea;border-radius:8px;padding:10px 12px;
    white-space:pre-wrap;word-break:break-word}
code{font-family:Consolas,Menlo,monospace;font-size:9pt;background:#f4f1ea;padding:1px 5px;border-radius:4px}
a{color:__ACCD__}
.ph{background:#ffe58a;padding:0 4px;border-radius:4px}
.foot{margin-top:22px;padding-top:10px;border-top:1px solid #e3ddd1;text-align:center;font-size:8pt;color:#a39d91;letter-spacing:.05em}
"""


def hex_rgb(h):
    h = (h or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return None
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))


def shade(rgb, f):  # f<1 darker, f>1 mix with white
    if f <= 1:
        return tuple(int(c * f) for c in rgb)
    k = f - 1
    return tuple(int(c + (255 - c) * k) for c in rgb)


def build_html(md, title, handle, accent, direction):
    acc = hex_rgb(accent) or (201, 138, 18)
    lum = (0.2126 * acc[0] + 0.7152 * acc[1] + 0.0722 * acc[2]) / 255
    accd = shade(acc, 0.62 if lum > 0.55 else 0.85)
    accl = shade(acc, 1.9)
    css = CSS
    with open(FONT, "rb") as fh:
        css = css.replace("__FONT__", base64.b64encode(fh.read()).decode())
    for k, v in (("__ACCD__", accd), ("__ACCL__", accl), ("__ACC__", acc)):
        css = css.replace(k, "rgb(%d,%d,%d)" % v)
    lang_he = direction == "rtl"
    # the pack's own "# title" line becomes the cover title
    m = re.match(r"^\s*#\s+(.+)\n", md)
    if m and not title:
        title = m.group(1).strip()
    if m:
        md = md[m.end():]
    body = md_to_html(md)
    heads = re.findall(r"<h2[^>]*>(.*?)</h2>", body)
    toc = ""
    if len(heads) > 1:
        toc = ('<div class="toc"><b>' + ("מה יש בקובץ" if lang_he else "In this file") + "</b><ol>"
               + "".join(f"<li>{h}</li>" for h in heads) + "</ol></div>")
    date = datetime.date.today().strftime("%d.%m.%Y")
    meta = " · ".join(f'<span dir="ltr">{x}</span>' for x in [html.escape(handle or ""), date] if x)
    title = title or ("חבילת התוכן שלכם" if lang_he else "Your content pack")
    # if there is intro text before the first h2, keep it after the cover
    return f"""<!DOCTYPE html><html lang="{'he' if lang_he else 'en'}" dir="{direction}"><head><meta charset="utf-8">
<title>{html.escape(title)}</title><style>{css}</style></head><body>
<div class="cover"><div class="brand">CONTENT MULTIPLIER</div><h1 dir="auto">{inline(title)}</h1>
<div class="meta">{meta}</div></div>
{toc}
{body}
<div class="foot">CONTENT MULTIPLIER · by Dolev Harush | AXIS</div>
</body></html>"""


# --------------------------------------------------------------------------- html -> pdf
def find_browser():
    names = ["chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "msedge",
             "microsoft-edge", "microsoft-edge-stable", "brave-browser"]
    for nm in names:
        p = shutil.which(nm)
        if p:
            return p
    env = os.environ
    cands = []
    for base in (env.get("PROGRAMFILES"), env.get("PROGRAMFILES(X86)"), env.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                      os.path.join(base, "Chromium", "Application", "chrome.exe"),
                      os.path.join(base, "BraveSoftware", "Brave-Browser", "Application", "brave.exe")]
    cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
    cands += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium*/chrome-linux*/chrome")))
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def pdf_with_browser(exe, html_path, pdf_path):
    prof = tempfile.mkdtemp(prefix="cm-pdf-")
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/").lstrip("/")
    cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           f"--user-data-dir={prof}", "--no-pdf-header-footer", "--print-to-pdf-no-header",
           f"--print-to-pdf={os.path.abspath(pdf_path)}", url]
    if sys.platform.startswith("linux"):
        cmd.insert(1, "--no-sandbox")
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    except Exception:
        pass
    shutil.rmtree(prof, ignore_errors=True)
    return os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 1000


def pdf_with_soffice(html_path, pdf_path):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return False
    outdir = tempfile.mkdtemp(prefix="cm-lo-")
    try:
        subprocess.run([exe, "--headless", "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", outdir,
                        html_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        made = os.path.join(outdir, os.path.splitext(os.path.basename(html_path))[0] + ".pdf")
        if os.path.exists(made):
            shutil.move(made, pdf_path)
    except Exception:
        pass
    shutil.rmtree(outdir, ignore_errors=True)
    return os.path.exists(pdf_path)


def pdf_with_weasyprint(html_path, pdf_path):
    try:
        import weasyprint  # noqa
    except Exception:
        return False
    try:
        weasyprint.HTML(filename=html_path).write_pdf(pdf_path)
    except Exception:
        return False
    return os.path.exists(pdf_path)


def write_txt(md, path):
    """Plain text for copy-paste: no Markdown marks, publishable blocks framed by lines."""
    out = []
    for ln in md.replace("\r\n", "\n").split("\n"):
        s = ln.strip()
        if s.startswith(":::copy"):
            out.append("----- " + (s[len(":::copy"):].strip() or COPY_LABEL) + " -----")
            continue
        if s == ":::":
            out.append("-" * 24)
            continue
        if re.match(r"^\|?\s*:?-{2,}", s) and set(s) <= set("|-: "):
            continue
        if re.match(r"^(-{3,}|\*{3,})$", s):
            out.append("")
            out.append("=" * 32)
            continue
        ln = re.sub(r"^#{1,3}\s+", "", ln)
        ln = ln.replace("**", "").replace("`", "")
        ln = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", ln)
        out.append(ln.rstrip())
    txt = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig") as fh:  # BOM: Notepad/TextEdit open Hebrew correctly
        fh.write(txt)


def main():
    ap = argparse.ArgumentParser(description="Turn the written pack (Markdown) into one tidy PDF")
    ap.add_argument("pack")
    ap.add_argument("--out", required=True, help="the .pdf to create")
    ap.add_argument("--title")
    ap.add_argument("--handle")
    ap.add_argument("--accent", help="brand colour, e.g. #1FAA59")
    ap.add_argument("--dir", default="auto", choices=["auto", "rtl", "ltr"])
    ap.add_argument("--keep-html", action="store_true")
    ap.add_argument("--docx", help="also write a Word copy for reading and copy-paste (Hebrew copies cleanly from it)")
    ap.add_argument("--txt", help="also write a plain-text copy (older option; --docx is the default delivery)")
    a = ap.parse_args()
    with open(a.pack, encoding="utf-8-sig") as fh:
        md = fh.read()
    direction = detect_dir(md) if a.dir == "auto" else a.dir
    page = build_html(md, a.title, a.handle, a.accent, direction)
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="cm-pack-")
    html_path = os.path.join(tmp, "pack.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    if os.path.exists(out):
        os.remove(out)
    engine = None
    exe = find_browser()
    if exe and pdf_with_browser(exe, html_path, out):
        engine = "browser"
    elif pdf_with_soffice(html_path, out):
        engine = "libreoffice"
    elif pdf_with_weasyprint(html_path, out):
        engine = "weasyprint"
    keep = os.path.splitext(out)[0] + ".html"
    if engine is None:
        shutil.copy(html_path, keep)
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"NO_PDF_ENGINE: no Chrome/Edge/Chromium, LibreOffice or WeasyPrint here. Kept the designed page: {keep}")
        print("Deliver the .html (it opens in any browser; Ctrl+P -> Save as PDF), or install a browser and rerun.")
        sys.exit(2)
    if a.keep_html:
        shutil.copy(html_path, keep)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"PDF: {out}  ({os.path.getsize(out) // 1024}KB, via {engine})")
    if a.docx:
        sys.path.insert(0, HERE)
        import pack_docx
        meta = " · ".join("\u200e" + x + "\u200e" for x in [a.handle or "", datetime.date.today().strftime("%d.%m.%Y")] if x)
        os.makedirs(os.path.dirname(os.path.abspath(a.docx)) or ".", exist_ok=True)
        pack_docx.write_docx(md, a.docx, hex_rgb(a.accent) or (201, 138, 18), direction, a.title, meta)
        print(f"DOCX: {os.path.abspath(a.docx)}")
    if a.txt:
        write_txt(md, a.txt)
        print(f"TXT: {os.path.abspath(a.txt)}")


if __name__ == "__main__":
    main()
