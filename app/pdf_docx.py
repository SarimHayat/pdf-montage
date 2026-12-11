"""PDF -> Word.

convert_editable(): rebuilds the document as normal Word content (headings, paragraphs, bullet and numbered
lists, tables, pictures, right-to-left paragraphs) so it flows and is easy to edit. It doesn't try to copy the
exact page layout: text boxes, coloured panels and multi-column layouts become ordinary paragraphs in reading order.

repair_docx(): pdf2docx ("keep the look" mode) writes some values Word doesn't accept, e.g. border sizes like
6.3999 and colours like #444444. Word then drops the table borders (or calls the file damaged); this fixes them.
"""
from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from pathlib import Path

RTL_CHARS = re.compile(r"[֐-ࣿיִ-﷿ﹰ-ﻼ]")
LETTERS = re.compile(r"\w")
BULLETS = "•◦▪▫‣●○■□➢►▶✓✔-–—*·"
NUMBERED = re.compile(r"^\s*(?:\(?\d{1,3}[.)]|\(?[a-zA-Z][.)]|[ivxIVX]{1,4}[.)])\s+")
NUMERIC = re.compile(r"^[\s(+\-−]*[$€£¥₹]?\s*[\d.,]+\s*%?\)?$")
FONT_NAMES = {"arialmt": "Arial", "timesnewromanpsmt": "Times New Roman", "timesnewroman": "Times New Roman",
              "couriernewpsmt": "Courier New", "helvetica": "Arial", "times": "Times New Roman",
              "segoeui": "Segoe UI", "symbolmt": "Symbol"}


# ---------------------------------------------------------------- small helpers
def clean_font(name: str) -> str:
    name = re.sub(r"^[A-Z]{6}\+", "", name or "")             # subset prefix: ABCDEF+Calibri
    name = re.split(r"[-,]", name)[0]                          # Calibri-Bold, Arial,Bold
    name = re.sub(r"(PSMT|MT|PS)$", "", name)
    key = name.lower()
    if key in FONT_NAMES:
        return FONT_NAMES[key]
    if " " not in name:
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)       # TimesNewRoman -> Times New Roman
    return name or "Calibri"


def is_bold(span) -> bool:
    return bool(span["flags"] & 16) or bool(re.search(r"bold|black|heavy|semibold|demi", span["font"], re.I))


def is_italic(span) -> bool:
    return bool(span["flags"] & 2) or bool(re.search(r"italic|oblique", span["font"], re.I))


def colour(span):
    c = span.get("color", 0) or 0
    r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
    return None if max(r, g, b) < 70 else f"{r:02X}{g:02X}{b:02X}"   # near black: leave it to the style


def is_rtl(text: str) -> bool:
    letters = len(LETTERS.findall(text))
    return letters > 0 and len(RTL_CHARS.findall(text)) / letters > 0.3


def centre_of(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def inside(b, box, pad=1.0):
    x, y = centre_of(b)
    return box[0] - pad <= x <= box[2] + pad and box[1] - pad <= y <= box[3] + pad


# ---------------------------------------------------------------- reading the PDF
class Line:
    """One visual line: the pieces of text that sit on the same baseline inside a block."""

    def __init__(self, page, key, bbox, pieces, rtl):
        self.page, self.key, self.bbox, self.pieces, self.rtl = page, key, bbox, pieces, rtl
        self.text = "".join(p[0] for p in pieces)
        sizes = Counter()
        for t, f in pieces:
            sizes[f["size"]] += len(t.strip())
        self.size = sizes.most_common(1)[0][0] if sizes else 0
        self.bold = all(f["bold"] for t, f in pieces if t.strip())
        self.tabbed = any(t == "\t" for t, f in pieces)
        self.bullet = False


def visual_lines(page, pno, block):
    """Group a block's lines by baseline and turn spans into (text, format) pieces."""
    rows = []
    for ln in block["lines"]:
        spans = [s for s in ln["spans"] if s["text"]]
        if not spans:
            continue
        y = ln["bbox"][3]
        for r in rows:
            if abs(r["y"] - y) < 2.5:
                r["lines"].append(ln)
                break
        else:
            rows.append({"y": y, "lines": [ln]})
    out = []
    for i, r in enumerate(rows):
        text = "".join(s["text"] for ln in r["lines"] for s in ln["spans"])
        rtl = is_rtl(text)
        parts = sorted(r["lines"], key=lambda ln: -ln["bbox"][0] if rtl else ln["bbox"][0])
        pieces, prev = [], None
        for ln in parts:
            if prev is not None:
                gap = (prev["bbox"][0] - ln["bbox"][2]) if rtl else (ln["bbox"][0] - prev["bbox"][2])
                size = max(s["size"] for s in ln["spans"])
                if gap > size * 1.2:
                    pieces.append(("\t", None))
                elif pieces and not pieces[-1][0].endswith(" ") and not ln["spans"][0]["text"].startswith(" "):
                    pieces.append((" ", pieces[-1][1]))
            for s in ln["spans"]:
                if not s["text"]:
                    continue
                pieces.append((s["text"], {"bold": is_bold(s), "italic": is_italic(s), "color": colour(s),
                                           "size": round(s["size"] * 2) / 2, "font": clean_font(s["font"])}))
            prev = ln
        x0 = min(ln["bbox"][0] for ln in r["lines"])
        x1 = max(ln["bbox"][2] for ln in r["lines"])
        y0 = min(ln["bbox"][1] for ln in r["lines"])
        y1 = max(ln["bbox"][3] for ln in r["lines"])
        pieces = [(t, f if f else {"bold": False, "italic": False, "color": None, "size": 0, "font": ""}) for t, f in pieces]
        out.append(Line(pno, (block["number"], i), (x0, y0, x1, y1), pieces, rtl))
    return out


def page_items(page, pno):
    """Everything on a page in reading order: Line objects, ("table", ...) and ("image", ...)."""
    import pymupdf
    d = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)  # images fetched below
    try:
        tables = [t for t in page.find_tables().tables if t.row_count >= 2 and t.col_count >= 2]
    except Exception:
        tables = []
    tboxes = [tuple(t.bbox) for t in tables]
    dots = [x["rect"] for x in page.get_drawings()
            if x.get("fill") is not None and x["rect"].width < 8 and x["rect"].height < 8
            and abs(x["rect"].width - x["rect"].height) < 2]
    items, table_keys = [], {}
    for b in d["blocks"]:
        if b["type"] != 0:
            continue
        hit = next((i for i, tb in enumerate(tboxes) if inside(b["bbox"], tb)), None)
        if hit is not None:
            table_keys[hit] = min(table_keys.get(hit, (1e9, 0)), (b["number"], 0))
            continue
        for ln in visual_lines(page, pno, b):
            cy = (ln.bbox[1] + ln.bbox[3]) / 2
            ln.bullet = any(0 < ln.bbox[0] - r.x1 < 25 and r.y0 - 2 < cy < r.y1 + 2 + ln.size * 0.3 for r in dots)
            items.append(ln)
    for i, t in enumerate(tables):
        key = table_keys.get(i)
        if key is None:  # no text inside (unlikely): put it where it sits on the page
            after = [it.key for it in items if isinstance(it, Line) and it.bbox[1] >= t.bbox[1]]
            key = (min(after)[0] - 0.5, 0) if after else (1e8, 0)
        else:
            key = (key[0] - 0.5, 0)
        items.append(("table", key, t, page))
    for img in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = img["bbox"]
        if x1 - x0 < 24 or y1 - y0 < 24 or not img.get("xref"):
            continue
        after = [it.key for it in items if isinstance(it, Line) and it.bbox[1] >= y0 - 2]
        key = (min(after)[0] - 0.25, 0) if after else (1e8 + y0, 0)
        items.append(("image", key, img, page))
    items.sort(key=lambda it: it.key if isinstance(it, Line) else it[1])
    return items


def repeating_lines(pdf, all_items):
    """Text repeated at the top or bottom of most pages (running headers/footers) and bare page numbers."""
    n = len(pdf)
    seen = Counter()
    band = {}
    for pno, items in enumerate(all_items):
        h = pdf[pno].rect.height
        for it in items:
            if not isinstance(it, Line):
                continue
            top, bottom = it.bbox[3] < h * 0.09, it.bbox[1] > h * 0.91
            if not (top or bottom):
                continue
            norm = re.sub(r"\d+", "#", it.text.strip())
            if re.fullmatch(r"(page\s*)?#(\s*(of|/)\s*#)?|[-–]\s*#\s*[-–]", norm, re.I):
                band[id(it)] = "drop"
                continue
            seen[(norm, top)] += 1
            band[id(it)] = (norm, top)
    keep_as = {}
    for k, v in band.items():
        if v == "drop":
            keep_as[k] = "drop"
        elif n >= 2 and seen[v] >= max(2, n * 0.5):
            keep_as[k] = "header" if v[1] else "footer"
    return keep_as


# ---------------------------------------------------------------- writing Word
def convert_editable(src: Path, out: Path) -> None:
    import pymupdf
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    pdf = pymupdf.open(str(src))
    if pdf.needs_pass:
        raise PermissionError("password")
    all_items = [page_items(pdf[i], i) for i in range(len(pdf))]
    lines = [it for items in all_items for it in items if isinstance(it, Line)]

    sizes, fonts = Counter(), Counter()
    for ln in lines:
        for t, f in ln.pieces:
            if t.strip() and f["size"]:
                sizes[f["size"]] += len(t)
                fonts[f["font"]] += len(t)
    body = sizes.most_common(1)[0][0] if sizes else 11.0
    body_font = fonts.most_common(1)[0][0] if fonts else "Calibri"
    furniture = repeating_lines(pdf, all_items)

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = body_font, Pt(body)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(a), body_font)
    for el in doc.styles.element.iter(qn("w:rFonts")):  # theme fonts would win over the PDF's own font
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            el.attrib.pop(qn(a), None)
        for a in ("w:ascii", "w:hAnsi", "w:cs"):
            el.set(qn(a), body_font)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.08

    first = pdf[0].rect
    body_lines = [ln for ln in lines if id(ln) not in furniture]
    xs0 = [ln.bbox[0] for ln in body_lines if ln.page == 0] or [72]
    xs1 = [ln.bbox[2] for ln in body_lines if ln.page == 0] or [first.width - 72]
    ys0 = [ln.bbox[1] for ln in body_lines if ln.page == 0] or [72]
    left = min(max(min(xs0), 18), 144)
    right = min(max(first.width - max(xs1), 18), 144)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Pt(first.width), Pt(first.height)
    sec.left_margin, sec.right_margin = Pt(left), Pt(right)
    sec.top_margin = Pt(min(max(min(ys0) - 4, 36), 90))
    sec.bottom_margin = Pt(54)
    text_w = first.width - left - right
    centre_x = left + text_w / 2

    # running headers and footers go into Word's header/footer, once
    for where in ("header", "footer"):
        texts = []
        for ln in lines:
            if furniture.get(id(ln)) == where and ln.text.strip() not in texts:
                texts.append(ln.text.strip())
        if texts:
            part = sec.header if where == "header" else sec.footer
            part.paragraphs[0].text = texts[0]
            for t in texts[1:3]:
                part.add_paragraph(t)

    def heading_level(size):
        r = size / body if body else 1
        return 1 if r >= 1.7 else 2 if r >= 1.3 else 3 if r >= 1.12 else 0

    def set_rtl(p):
        ppr = p._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        ppr.insert(0, bidi)

    def add_runs(p, pieces, heading):
        merged = []
        for t, f in pieces:
            if merged and merged[-1][1] == f:
                merged[-1][0] += t
            else:
                merged.append([t, f])
        for t, f in merged:
            if t == "\t":
                p.add_run().add_tab()
                continue
            r = p.add_run(t)
            r.bold = f["bold"] or None
            r.italic = f["italic"] or None
            if f["color"]:
                r.font.color.rgb = RGBColor.from_string(f["color"])
            elif heading:
                r.font.color.rgb = RGBColor(0, 0, 0)
            if f["size"] and (heading or abs(f["size"] - body) > 0.6):
                r.font.size = Pt(f["size"])
            if f["font"] and (heading or f["font"] != body_font):
                r.font.name = f["font"]
                r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), f["font"])
            if RTL_CHARS.search(t):
                rtl = OxmlElement("w:rtl")
                r._r.get_or_add_rPr().append(rtl)

    def centred(ls):
        return all(abs((ln.bbox[0] + ln.bbox[2]) / 2 - centre_x) < 4 and ln.bbox[2] - ln.bbox[0] < text_w * 0.85 for ln in ls)

    para = None  # the paragraph being built: dict(lines, kind)

    def flush():
        nonlocal para
        if not para:
            return
        ls, kind = para["lines"], para["kind"]
        pieces = []
        for i, ln in enumerate(ls):
            lp = list(ln.pieces)
            if i == 0 and kind == "bullet" and lp and lp[0][0].lstrip()[:1] in BULLETS:
                t, f = lp[0]
                lp[0] = (t.lstrip()[1:].lstrip(), f)
            if i > 0 and pieces:
                prev = pieces[-1][0]
                if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha() and ln.text[:1].islower():
                    pieces[-1] = (prev[:-1], pieces[-1][1])
                elif not prev.endswith(" ") and not ln.text.startswith(" "):
                    pieces.append((" ", pieces[-1][1]))
            pieces.extend(lp)
        size = Counter()
        for ln in ls:
            size[ln.size] += len(ln.text)
        level = heading_level(size.most_common(1)[0][0]) if kind == "text" and len(ls) <= 3 else 0
        rtl = is_rtl("".join(ln.text for ln in ls))
        if level:
            p = doc.add_paragraph(style=f"Heading {level}")
        elif kind == "bullet":
            p = doc.add_paragraph(style="List Bullet")
        else:
            p = doc.add_paragraph()
            if kind == "number":
                p.paragraph_format.left_indent = Pt(18)
                p.paragraph_format.first_line_indent = Pt(-18)
                p.paragraph_format.space_after = Pt(2)
            elif not rtl and not centred(ls):
                ind = ls[0].bbox[0] - left
                if 12 <= ind < text_w * 0.25 and all(abs(ln.bbox[0] - ls[0].bbox[0]) < 4 for ln in ls):
                    p.paragraph_format.left_indent = Pt(min(ind, text_w / 2))
        if kind == "bullet":
            p.paragraph_format.space_after = Pt(2)
        if rtl:
            set_rtl(p)
        elif centred(ls):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(p, pieces, bool(level))
        para = None

    def starts_new(ln, prev):
        if prev is None or ln.tabbed or prev.tabbed or ln.bullet:
            return True
        if NUMBERED.match(ln.text) and (para["kind"] == "number" or prev.text.rstrip()[-1:] in ".:;!?" ):
            return True
        if ln.text.lstrip()[:2] in [c + " " for c in BULLETS if c not in "-*"]:
            return True
        if abs(ln.size - prev.size) > 0.6 or ln.bold != prev.bold and len(prev.text) < 120:
            return True
        if ln.page != prev.page:  # carry a sentence over the page break
            return not (prev.text.rstrip()[-1:] not in ".:;!?" and ln.text[:1].islower())
        gap = ln.bbox[1] - prev.bbox[3]
        if gap < -2 and ln.bbox[0] > prev.bbox[2] - 2 and prev.text.rstrip()[-1:] not in ".:;!?" \
                and abs(ln.size - prev.size) < 0.6:
            return False  # the paragraph carries on at the top of the next column
        if gap < -2 or gap > ln.size * 0.55:  # went back up (next column) or a paragraph gap
            return True
        if not ln.rtl and abs(ln.bbox[0] - prev.bbox[0]) > 4 and ln.bbox[1] > prev.bbox[1] and not (para["kind"] in ("bullet", "number") and ln.bbox[0] > prev.bbox[0] - 4):
            return ln.bbox[0] < prev.bbox[0] - 4 or len(para["lines"]) > 1
        if prev.bbox[2] < left + text_w * 0.8 and prev.text.rstrip()[-1:] in ".!?:" and not prev.rtl:
            return True
        return False

    last_table = None  # (docx table, column count) when the last thing written was a table
    prev = None
    for items in all_items:
        for it in items:
            if isinstance(it, Line):
                if id(it) in furniture or not it.text.strip():
                    continue
                if para and not starts_new(it, prev):
                    para["lines"].append(it)
                else:
                    flush()
                    kind = "bullet" if it.bullet or it.text.lstrip()[:2] in [c + " " for c in BULLETS] else \
                        "number" if NUMBERED.match(it.text) else "text"
                    para = {"lines": [it], "kind": kind}
                prev = it
                last_table = None
                continue
            flush()
            prev = None
            what, key, obj, page = it
            if what == "image":
                try:
                    img = pdf.extract_image(obj["xref"])
                    data, ext = img["image"], img["ext"].lower()
                    if ext not in ("png", "jpeg", "jpg", "gif", "bmp") or img.get("smask"):
                        pix = pymupdf.Pixmap(pdf, obj["xref"])
                        if img.get("smask"):
                            pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(pdf, img["smask"]))
                        if pix.n - pix.alpha >= 4:
                            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                        data = pix.tobytes("png")
                    w = min(obj["bbox"][2] - obj["bbox"][0], text_w)
                    doc.add_picture(io.BytesIO(data), width=Pt(w))
                    pic = doc.paragraphs[-1]
                    bx = (obj["bbox"][0] + obj["bbox"][2]) / 2
                    if abs(bx - centre_x) < 6 and w < text_w - 4:
                        pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
                except Exception:
                    pass
                last_table = None
                continue
            # a table
            rows = obj.extract()
            spans = [s for b in page.get_text("dict", clip=obj.bbox)["blocks"] if b["type"] == 0
                     for ln in b["lines"] for s in ln["spans"] if s["text"].strip()]
            cells = [[(c if c is not None else None) for c in r] for r in rows]
            ncol = obj.col_count
            if last_table is not None and last_table[1] == ncol:
                t = last_table[0]
                head = [c.text for c in t.rows[0].cells]
                if [((c or "").strip()) for c in cells[0]] == [h.strip() for h in head]:
                    cells = cells[1:]  # repeated header row on the next page
                start = len(t.rows)
                for _ in cells:
                    t.add_row()
            else:
                t = doc.add_table(rows=len(cells), cols=ncol)
                t.style = "Table Grid"
                start = 0
                try:  # column widths as in the PDF
                    edges = sorted({round(c[0]) for r in obj.rows for c in r.cells if c} | {round(obj.bbox[2])})
                    if len(edges) == ncol + 1:
                        t.autofit = False
                        for ci in range(ncol):
                            w = Pt(min(edges[ci + 1] - edges[ci], text_w))
                            t.columns[ci].width = w
                            for cell in t.columns[ci].cells:
                                cell.width = w
                except Exception:
                    pass
            for ri, r in enumerate(cells):
                row = t.rows[start + ri]
                src_row = obj.rows[ri + (len(rows) - len(cells))] if hasattr(obj, "rows") else None
                for ci in range(ncol):
                    val = r[ci] if ci < len(r) else None
                    if val is None:
                        if ci > 0:
                            try:
                                row.cells[ci - 1].merge(row.cells[ci])
                            except Exception:
                                pass
                        continue
                    text = re.sub(r"\s*\n\s*", " ", val).strip()
                    cell = row.cells[ci]
                    cp = cell.paragraphs[0]
                    cp.paragraph_format.space_after = Pt(0)
                    box = src_row.cells[ci] if src_row is not None and ci < len(src_row.cells) else None
                    bold = False
                    if box:
                        inner = [s for s in spans if inside(s["bbox"], box)]
                        bold = bool(inner) and all(is_bold(s) for s in inner)
                    run = cp.add_run(text)
                    run.bold = bold or None
                    if is_rtl(text):
                        set_rtl(cp)
                    elif NUMERIC.match(text) and text:
                        cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if start == 0:
                doc.add_paragraph().paragraph_format.space_after = Pt(0)  # a little room after the table
            last_table = (t, ncol)  # a table on the next page with the same columns continues this one
    flush()

    # remove spacer paragraphs that ended up between a table and its continuation
    body_el = doc.element.body
    for el in list(body_el):
        if el.tag == qn("w:p") and not el.xpath(".//w:t") and not el.xpath(".//w:drawing"):
            nxt, prv = el.getnext(), el.getprevious()
            if nxt is not None and nxt.tag == qn("w:tbl") and prv is not None and prv.tag == qn("w:tbl"):
                body_el.remove(el)

    if not any(p.text.strip() for p in doc.paragraphs) and not doc.tables and not doc.inline_shapes:
        raise ValueError("empty")
    doc.save(str(out))
    pdf.close()


def repair_docx(path: Path) -> None:
    """Make pdf2docx output valid: whole-number sizes and colours without '#'."""
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("word/") and item.filename.endswith(".xml"):
                s = data.decode("utf8")
                s = re.sub(r'(w:(?:sz|space|w|val|before|after|line|left|right|hanging|firstLine|start|end))="(-?\d+\.\d+)"',
                           lambda m: f'{m.group(1)}="{round(float(m.group(2)))}"', s)
                s = re.sub(r'(w:(?:color|fill))="#([0-9A-Fa-f]{6})"', r'\1="\2"', s)
                data = s.encode("utf8")
            zout.writestr(item, data)
    path.write_bytes(buf.getvalue())
