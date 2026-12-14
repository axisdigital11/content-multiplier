"""Word (.docx) copy of the pack - no dependencies (raw Office Open XML in a zip).

Used by make_pack.py --docx. Headings, bold labels, the publishable text in a shaded box,
tables, lists, highlighted placeholders. RTL for Hebrew/Arabic. Opens in Word, Google Docs,
Pages and LibreOffice, and copies cleanly (unlike text copied out of a PDF).
"""
import re
import zipfile
from xml.sax.saxutils import escape

RTL_CHARS = re.compile(r"[֐-׿؀-ۿיִ-﷿]")
FONT = "Arial"


def _x(t):
    return escape(t, {'"': "&quot;"})


# ------------------------------------------------------------------ inline -> runs
INLINE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?://[^)\s]+)\)|(\[(?:כאן|here|HERE|Here)(?::[^\]]*)?\])")


def runs(text, bold=False, size=None, color=None, rtl_doc=True, label_color=None):
    out = []
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], {}))
        if m.group(1) is not None:
            out.append((m.group(1), {"b": True}))
        elif m.group(2) is not None:
            out.append((m.group(2), {"code": True}))
        elif m.group(3) is not None:
            out.append((f"{m.group(3)} ({m.group(4)})", {"link": True}))
        else:
            out.append((m.group(5), {"hl": True}))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], {}))
    xml = []
    for t, f in out:
        if not t:
            continue
        rpr = [f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>']
        if bold or f.get("b"):
            rpr.append("<w:b/><w:bCs/>")
        c = color or ("1D6FB8" if f.get("link") else None)
        if label_color and f.get("b") and (t.rstrip().endswith(":") or t.startswith("[")) and len(t) <= 40:
            c = label_color
        if c:
            rpr.append(f'<w:color w:val="{c}"/>')
        if size:
            rpr.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
        if f.get("hl"):
            rpr.append('<w:highlight w:val="yellow"/>')
        if f.get("code"):
            rpr.append('<w:shd w:val="clear" w:color="auto" w:fill="EFEBE3"/>')
        if rtl_doc and RTL_CHARS.search(t):
            rpr.append("<w:rtl/>")
        xml.append(f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{_x(t)}</w:t></w:r>')
    return "".join(xml)


def para(text_runs, rtl, style=None, extra_ppr="", keep_next=False):
    ppr = []
    if style:
        ppr.append(f'<w:pStyle w:val="{style}"/>')
    if keep_next:
        ppr.append("<w:keepNext/>")
    ppr.append(extra_ppr)
    if rtl:
        ppr.append("<w:bidi/>")
    return f'<w:p><w:pPr>{"".join(ppr)}</w:pPr>{text_runs}</w:p>'


def page_break():
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


NO_SPACE = '<w:spacing w:after="0"/>'
COPY_PPR = ('<w:pBdr><w:top w:val="single" w:sz="8" w:space="4" w:color="{c}"/>'
            '<w:left w:val="single" w:sz="8" w:space="6" w:color="{c}"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="4" w:color="{c}"/>'
            '<w:right w:val="single" w:sz="8" w:space="6" w:color="{c}"/></w:pBdr>'
            '<w:shd w:val="clear" w:color="auto" w:fill="{f}"/><w:spacing w:after="0"/>'
            '<w:ind w:left="170" w:right="170"/>')


def table(rows, rtl, accent):
    if not rows:
        return ""
    ncol = max(len(r) for r in rows)
    tblpr = ('<w:tblPr><w:tblW w:w="5000" w:type="pct"/>' + ("<w:bidiVisual/>" if rtl else "")
             + '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="D9D2C5"/><w:bottom w:val="single" w:sz="4" w:color="D9D2C5"/>'
             '<w:insideH w:val="single" w:sz="4" w:color="D9D2C5"/><w:insideV w:val="single" w:sz="4" w:color="E8E2D7"/>'
             '<w:left w:val="single" w:sz="4" w:color="D9D2C5"/><w:right w:val="single" w:sz="4" w:color="D9D2C5"/></w:tblBorders>'
             '<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="90" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/>'
             '<w:right w:w="90" w:type="dxa"/></w:tblCellMar></w:tblPr>')
    out = ["<w:tbl>", tblpr, "<w:tblGrid>" + "".join('<w:gridCol w:w="1000"/>' for _ in range(ncol)) + "</w:tblGrid>"]
    for ri, r in enumerate(rows):
        r = r + [""] * (ncol - len(r))
        out.append("<w:tr>" + ('<w:trPr><w:tblHeader/></w:trPr>' if ri == 0 else ""))
        for c in r:
            shd = '<w:shd w:val="clear" w:color="auto" w:fill="17161A"/>' if ri == 0 else ""
            cell_runs = runs(c, bold=ri == 0, size=18, color="FFFFFF" if ri == 0 else None, rtl_doc=rtl)
            cell_p = para(cell_runs, rtl, extra_ppr=NO_SPACE)
            out.append(f'<w:tc><w:tcPr>{shd}</w:tcPr>{cell_p}</w:tc>')
        out.append("</w:tr>")
    out.append("</w:tbl>")
    out.append(para("", rtl))
    return "".join(out)


# ------------------------------------------------------------------ markdown -> blocks
# "שקופית 3:", "סטורי 2:", "Slide 4:", "[0-3 שנ']" at the start of a line inside the copy box -> bold label
SECTION_LABEL = re.compile(r"^(?:(?:שקופית|סטורי|פריים|סצנה|סצינה|Slide|Frame|Story|Scene)\s*\d+\s*[:.|-]|\[[^\]]{1,18}\])\s*")
LIST_RE = re.compile(r"^([-*•]|\d+[.)])\s+")


def blocks(md):
    lines = md.replace("\r\n", "\n").split("\n")
    i, n = 0, len(lines)
    buf = []
    out = []

    def flush():
        if buf:
            out.append(("p", list(buf)))
            buf.clear()

    while i < n:
        s = lines[i].strip()
        if s.startswith("```"):
            flush()
            j = i + 1
            code = []
            while j < n and not lines[j].strip().startswith("```"):
                code.append(lines[j])
                j += 1
            out.append(("pre", code))
            i = j + 1
            continue
        if s.startswith(":::copy"):
            flush()
            j = i + 1
            inner = []
            while j < n and lines[j].strip() != ":::":
                inner.append(lines[j])
                j += 1
            out.append(("copy", s[len(":::copy"):].strip(), inner))
            i = j + 1
            continue
        if s == ":::":
            flush()
            i += 1
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", s)
        if m:
            flush()
            out.append(("h%d" % len(m.group(1)), m.group(2)))
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", s):
            flush()
            i += 1
            continue
        if s.startswith("|"):
            flush()
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.match(r"^:?-{2,}:?$", c or "-") for c in cells):
                    rows.append(cells)
                i += 1
            out.append(("table", rows))
            continue
        if LIST_RE.match(s):
            flush()
            items = []
            ordered = bool(re.match(r"^\d", s))
            while i < n and LIST_RE.match(lines[i].strip()):
                items.append(LIST_RE.sub("", lines[i].strip()))
                i += 1
            out.append(("ol" if ordered else "ul", items))
            continue
        if s.startswith(">"):
            flush()
            q = []
            while i < n and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(("quote", q))
            continue
        if not s:
            flush()
            i += 1
            continue
        buf.append(s)
        i += 1
    flush()
    return out


def render_blocks(bl, rtl, accent, light, in_copy=False):
    xml = []
    seen_h2 = False
    copy_ppr = COPY_PPR.format(c=accent, f=light)
    for b in bl:
        k = b[0]
        if k == "h1":
            xml.append(para(runs(b[1], rtl_doc=rtl), rtl, "Title"))
        elif k == "h2":
            if seen_h2:
                xml.append(page_break())
            seen_h2 = True
            xml.append(para(runs(b[1], rtl_doc=rtl), rtl, "Heading1", keep_next=True))
        elif k == "h3":
            xml.append(para(runs(b[1], rtl_doc=rtl), rtl, "Heading2", keep_next=True))
        elif k == "p":
            for idx, ln in enumerate(b[1]):
                last = idx == len(b[1]) - 1
                sp = "" if last else '<w:spacing w:after="40"/>'
                if in_copy:
                    ln = SECTION_LABEL.sub(lambda m: "**" + m.group(0).strip() + "** ", ln, count=1)
                    xml.append(para(runs(ln, rtl_doc=rtl, label_color=accent), rtl, extra_ppr=copy_ppr))
                else:
                    xml.append(para(runs(ln, rtl_doc=rtl, label_color=accent), rtl, extra_ppr=sp))
            if in_copy:
                xml.append(para("", rtl, extra_ppr=copy_ppr))
        elif k == "copy":
            label = b[1] or "להעתקה"
            xml.append(para(runs(label, bold=True, size=18, color=accent, rtl_doc=rtl), rtl,
                            extra_ppr=copy_ppr, keep_next=True))
            xml.append(render_blocks(blocks("\n".join(b[2])), rtl, accent, light, in_copy=True))
            xml.append(para("", rtl))
        elif k in ("ul", "ol"):
            for n_, it in enumerate(b[1], 1):
                mark = f"{n_}. " if k == "ol" else "• "
                ppr = copy_ppr if in_copy else '<w:spacing w:after="40"/><w:ind w:left="284" w:hanging="284"/>'
                xml.append(para(runs(mark + it, rtl_doc=rtl), rtl, extra_ppr=ppr))
        elif k == "table":
            xml.append(table(b[1], rtl, accent))
        elif k == "quote":
            for ln in b[1]:
                xml.append(para(runs(ln, rtl_doc=rtl), rtl, extra_ppr='<w:ind w:left="340"/>'))
        elif k == "pre":
            for ln in b[1]:
                xml.append(para(runs("`%s`" % ln if ln.strip() else "", rtl_doc=rtl), rtl,
                                extra_ppr='<w:spacing w:after="0"/>'))
    return "".join(xml)


def styles_xml(rtl, accent):
    bidi = "<w:bidi/>" if rtl else ""
    rtl_r = "<w:rtl/>" if rtl else ""
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}" w:eastAsia="{FONT}"/>
<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US" w:bidi="he-IL"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr>{bidi}<w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr>{bidi}</w:pPr><w:rPr>{rtl_r}</w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
<w:pPr>{bidi}<w:spacing w:after="200"/><w:pBdr><w:bottom w:val="single" w:sz="12" w:space="6" w:color="{accent}"/></w:pBdr></w:pPr>
<w:rPr><w:b/><w:bCs/><w:sz w:val="44"/><w:szCs w:val="44"/><w:color w:val="17161A"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
<w:pPr>{bidi}<w:keepNext/><w:spacing w:before="120" w:after="160"/><w:shd w:val="clear" w:color="auto" w:fill="17161A"/><w:outlineLvl w:val="0"/></w:pPr>
<w:rPr><w:b/><w:bCs/><w:sz w:val="32"/><w:szCs w:val="32"/><w:color w:val="FFFFFF"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
<w:pPr>{bidi}<w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr>
<w:rPr><w:b/><w:bCs/><w:sz w:val="26"/><w:szCs w:val="26"/><w:color w:val="{accent}"/></w:rPr></w:style>
</w:styles>"""


def write_docx(md, path, accent_rgb=(201, 138, 18), direction="rtl", title=None, meta=""):
    rtl = direction == "rtl"
    lum = (0.2126 * accent_rgb[0] + 0.7152 * accent_rgb[1] + 0.0722 * accent_rgb[2]) / 255
    k = 0.62 if lum > 0.55 else 0.85
    acc = "%02X%02X%02X" % tuple(int(c * k) for c in accent_rgb)
    light = "%02X%02X%02X" % tuple(int(c + (255 - c) * 0.88) for c in accent_rgb)
    bl = blocks(md)
    if title and not any(b[0] == "h1" for b in bl):
        bl.insert(0, ("h1", title))
    body = []
    # cover line under the title
    for idx, b in enumerate(bl):
        if b[0] == "h1":
            body.append(render_blocks([b], rtl, acc, light))
            if meta:
                body.append(para(runs(meta, size=18, color="6B665E", rtl_doc=rtl), rtl))
            bl = bl[idx + 1:]
            break
    body.append(render_blocks(bl, rtl, acc, light))
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
            'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>' + ("<w:bidi/>" if rtl else "") + "</w:sectPr>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{"".join(body)}{sect}</w:body></w:document>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
             '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels", drels)
        z.writestr("word/styles.xml", styles_xml(rtl, acc))
