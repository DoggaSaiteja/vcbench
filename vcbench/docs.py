"""Documents: cleans the HTML typed into notes and memos, and turns it into a
print page or a real Word file (.docx) using only the standard library."""
import io
import re
import zipfile
from html import escape
from html.parser import HTMLParser

INLINE = {"b": "strong", "strong": "strong", "i": "em", "em": "em", "u": "u", "a": "a", "br": "br"}
BLOCK = {"p", "h1", "h2", "h3", "ul", "ol", "li", "blockquote", "table", "tr", "td", "th"}
DROP = {"script", "style", "title", "head", "iframe", "object", "svg", "template", "noscript"}


class _Clean(HTMLParser):
    """Allow a short list of tags, no attributes except safe links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP:
            self.skip += 1
            return
        if self.skip:
            return
        t = "p" if tag == "div" else INLINE.get(tag, tag)
        if t == "br":
            self.out.append("<br>")
        elif t == "a":
            href = (dict(attrs).get("href") or "").strip()
            if re.match(r"(https?://|mailto:)", href, re.I):
                self.out.append(f'<a href="{escape(href, quote=True)}">')
                self.stack.append("a")
            else:
                self.stack.append(None)
        elif t in BLOCK or t in ("strong", "em", "u"):
            if t in ("p", "h1", "h2", "h3") and "p" in self.stack:
                self._close("p")
            self.out.append(f"<{t}>")
            self.stack.append(t)

    def _close(self, t):
        if t in self.stack:
            while self.stack:
                x = self.stack.pop()
                if x:
                    self.out.append(f"</{x}>")
                if x == t:
                    break

    def handle_endtag(self, tag):
        if tag in DROP:
            self.skip = max(0, self.skip - 1)
            return
        t = "p" if tag == "div" else INLINE.get(tag, tag)
        if not self.skip and t != "br":
            if t == "a" and self.stack and self.stack[-1] is None:
                self.stack.pop()
            else:
                self._close(t)

    def handle_data(self, d):
        if not self.skip:
            self.out.append(escape(d, quote=False))


def clean(html, limit=400_000):
    p = _Clean()
    p.feed(str(html or "")[:limit])
    p.close()
    while p.stack:
        x = p.stack.pop()
        if x:
            p.out.append(f"</{x}>")
    out = "".join(p.out)
    return "" if not text_of(out) else out


def text_of(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html or "").replace("\xa0", " ").split())


# ---------- Word ----------

def _x(s):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s), quote=True)


SHADE = '<w:shd w:val="clear" w:color="auto" w:fill="F5F5F5"/>'


class _Word(HTMLParser):
    STYLE = {"h1": "Heading1", "h2": "Heading2", "h3": "Heading3", "blockquote": "Quote", "p": None}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.body, self.runs, self.links = [], [], []
        self.fmt = {"strong": 0, "em": 0, "u": 0}
        self.lists, self.nums, self.style, self.href = [], 0, None, None
        self.table = self.row = self.cell = None
        self.head = False

    def flush(self, force=False):
        if not self.runs and not force:
            return
        pr = ""
        if self.lists and self.cell is None:
            num, lvl = self.lists[-1], min(len(self.lists) - 1, 2)
            pr = f'<w:pStyle w:val="ListParagraph"/><w:numPr><w:ilvl w:val="{lvl}"/><w:numId w:val="{num}"/></w:numPr>'
        elif self.cell is not None:
            pr = '<w:pStyle w:val="TableText"/>'
        elif self.style:
            pr = f'<w:pStyle w:val="{self.style}"/>'
        para = f"<w:p>{'<w:pPr>' + pr + '</w:pPr>' if pr else ''}{''.join(self.runs)}</w:p>"
        self.runs = []
        (self.cell if self.cell is not None else self.body).append(para)

    def handle_starttag(self, t, attrs):
        if t in self.fmt:
            self.fmt[t] += 1
        elif t == "br":
            self.runs.append("<w:r><w:br/></w:r>")
        elif t == "a":
            self.links.append(dict(attrs).get("href", ""))
            self.href = len(self.links)
        elif t in ("ul", "ol"):
            self.flush()
            if t == "ol":
                self.nums += 1
            self.lists.append(1 if t == "ul" else 1 + self.nums)
        elif t == "li":
            self.flush()
        elif t == "table":
            self.flush()
            self.table = []
        elif t == "tr" and self.table is not None:
            self.row = []
        elif t in ("td", "th") and self.row is not None:
            self.cell, self.head = [], t == "th"
        elif t in self.STYLE:
            self.flush()
            self.style = self.STYLE[t] or self.style

    def handle_endtag(self, t):
        if t in self.fmt:
            self.fmt[t] = max(0, self.fmt[t] - 1)
        elif t == "a":
            self.href = None
        elif t in ("ul", "ol"):
            self.flush()
            if self.lists:
                self.lists.pop()
        elif t == "li":
            self.flush()
        elif t in ("td", "th") and self.cell is not None:
            self.flush()
            self.row.append((self.head, self.cell or ["<w:p/>"]))
            self.cell = None
        elif t == "tr" and self.row:
            self.table.append(self.row)
            self.row = None
        elif t == "table" and self.table is not None:
            self._table()
            self.table = None
        elif t in self.STYLE:
            self.flush()
            if t != "p":
                self.style = None

    def _table(self):
        if not self.table:
            return
        n = max(len(r) for r in self.table)
        # wider columns for the ones that hold more text
        size = [max([12] + [min(60, len(re.sub("<[^>]+>", "", "".join(r[i][1])))) for r in self.table if i < len(r)])
                for i in range(n)]
        widths = [int(9360 * s / sum(size)) for s in size]
        rows = []
        for k, r in enumerate(self.table):
            r = r + [(False, ["<w:p/>"])] * (n - len(r))
            cells = ""
            for i, (is_head, paras) in enumerate(r):
                shade = SHADE if is_head else ""
                cells += (f'<w:tc><w:tcPr><w:tcW w:w="{widths[i]}" w:type="dxa"/>{shade}</w:tcPr>'
                          + "".join(paras) + "</w:tc>")
            hdr = "<w:tblHeader/>" if all(h for h, _ in r) and k == 0 else ""
            rows.append(f"<w:tr><w:trPr><w:cantSplit/>{hdr}</w:trPr>{cells}</w:tr>")
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        self.body.append(
            '<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/><w:tblW w:w="9360" w:type="dxa"/><w:tblLayout w:type="fixed"/></w:tblPr>'
            f'<w:tblGrid>{grid}</w:tblGrid>{"".join(rows)}</w:tbl><w:p><w:pPr><w:spacing w:after="60"/></w:pPr></w:p>')

    def handle_data(self, d):
        d = re.sub(r"\s+", " ", d)
        if not d.strip() and not self.runs:
            return
        pr = ""
        if self.href:
            pr += '<w:rStyle w:val="Hyperlink"/>'
        if self.fmt["strong"] or (self.cell is not None and self.head):
            pr += "<w:b/>"
        if self.fmt["em"]:
            pr += "<w:i/>"
        if self.fmt["u"]:
            pr += '<w:u w:val="single"/>'
        run = f'<w:r>{"<w:rPr>" + pr + "</w:rPr>" if pr else ""}<w:t xml:space="preserve">{_x(d)}</w:t></w:r>'
        if self.href:
            run = f'<w:hyperlink r:id="lnk{self.href}">{run}</w:hyperlink>'
        self.runs.append(run)


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def _style(sid, name, size, color="111111", bold=False, before=0, after=120, extra="", based="Normal", keep=False):
    return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="{based}"/><w:qFormat/>'
            f'<w:pPr>{"<w:keepNext/>" if keep else ""}{extra}<w:spacing w:before="{before}" w:after="{after}"/></w:pPr>'
            f'<w:rPr>{"<w:b/>" if bold else ""}<w:color w:val="{color}"/><w:sz w:val="{size}"/></w:rPr></w:style>')


def _styles():
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="D0D0D0"/>'
                     for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    return (f'{HEAD}<w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
            'w:cs="Calibri" w:eastAsia="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-IN"/></w:rPr></w:rPrDefault>'
            '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="271" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
            + _style("Title", "Title", 44, "111111", True, 0, 40)
            + _style("Subtitle", "Subtitle", 21, "666666", False, 0, 240,
                     '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="8" w:color="111111"/></w:pBdr>')
            + _style("Heading1", "heading 1", 30, "111111", True, 300, 90, '<w:outlineLvl w:val="0"/>', keep=True).replace(
                '<w:outlineLvl w:val="0"/><w:spacing w:before="300" w:after="90"/>',
                '<w:spacing w:before="300" w:after="90"/><w:outlineLvl w:val="0"/>')
            + _style("Heading2", "heading 2", 25, "111111", True, 220, 60, keep=True)
            + _style("Heading3", "heading 3", 22, "111111", True, 160, 40, keep=True)
            + _style("Quote", "Quote", 22, "666666", extra="").replace(
                '<w:spacing w:before="0" w:after="120"/>', '<w:spacing w:before="0" w:after="120"/><w:ind w:left="360"/>')
            + _style("ListParagraph", "List Paragraph", 22, after=50)
            + _style("TableText", "Table Text", 19, after=30, before=30)
            + '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="0B3BD1"/>'
              '<w:u w:val="single"/></w:rPr></w:style>'
              f'<w:style w:type="table" w:styleId="Grid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>{border}</w:tblBorders>'
              '<w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>')


def _numbering(count):
    def level(i, fmt, txt):
        return (f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{txt}"/><w:lvlJc w:val="left"/>'
                f'<w:pPr><w:ind w:left="{400 * (i + 1)}" w:hanging="280"/></w:pPr></w:lvl>')
    bullets = "".join(level(i, "bullet", c) for i, c in enumerate("•–•"))
    nums = "".join(level(i, "decimal", f"%{i + 1}.") for i in range(3))
    out = (f'{HEAD}<w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{bullets}</w:abstractNum>'
           f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{nums}</w:abstractNum>'
           '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>')
    for i in range(count):  # each numbered list starts again at 1
        out += (f'<w:num w:numId="{i + 2}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0">'
                '<w:startOverride w:val="1"/></w:lvlOverride></w:num>')
    return out + "</w:numbering>"


def docx(title, subtitle, html, footer=""):
    w = _Word()
    w.feed(html)
    w.flush()
    p = lambda st, t: f'<w:p><w:pPr><w:pStyle w:val="{st}"/></w:pPr><w:r><w:t xml:space="preserve">{_x(t)}</w:t></w:r></w:p>'
    document = (f'{HEAD}<w:document {W}><w:body>{p("Title", title)}{p("Subtitle", subtitle)}{"".join(w.body)}'
                '<w:sectPr><w:footerReference w:type="default" r:id="foot"/><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1200" w:right="1273" w:bottom="1100" w:left="1273" w:header="600" w:footer="500" w:gutter="0"/>'
                '</w:sectPr></w:body></w:document>')
    fld = '<w:r><w:rPr><w:sz w:val="17"/><w:color w:val="666666"/></w:rPr>{}</w:r>'
    foot = (f'{HEAD}<w:ftr {W}><w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="9360"/></w:tabs></w:pPr>'
            + fld.format(f'<w:t xml:space="preserve">{_x(footer)}</w:t>') + fld.format("<w:tab/>")
            + fld.format('<w:t xml:space="preserve">Page </w:t>') + fld.format('<w:fldChar w:fldCharType="begin"/>')
            + fld.format('<w:instrText xml:space="preserve"> PAGE </w:instrText>') + fld.format('<w:fldChar w:fldCharType="separate"/>')
            + fld.format("<w:t>1</w:t>") + fld.format('<w:fldChar w:fldCharType="end"/>') + "</w:p></w:ftr>")
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    P = "http://schemas.openxmlformats.org/package/2006/relationships"
    M = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    rels = "".join(f'<Relationship Id="lnk{i}" Type="{R}/hyperlink" Target="{_x(u)}" TargetMode="External"/>'
                   for i, u in enumerate(w.links, 1))
    files = {
        "[Content_Types].xml": f'{HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(f'<Override PartName="/word/{n}.xml" ContentType="{M}{t}+xml"/>' for n, t in
                      (("document", "document.main"), ("styles", "styles"), ("numbering", "numbering"), ("footer1", "footer")))
            + "</Types>",
        "_rels/.rels": f'{HEAD}<Relationships xmlns="{P}"><Relationship Id="r1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'{HEAD}<Relationships xmlns="{P}"><Relationship Id="sty" Type="{R}/styles" Target="styles.xml"/>'
            f'<Relationship Id="num" Type="{R}/numbering" Target="numbering.xml"/><Relationship Id="foot" Type="{R}/footer" Target="footer1.xml"/>{rels}</Relationships>',
        "word/document.xml": document, "word/styles.xml": _styles(), "word/numbering.xml": _numbering(w.nums), "word/footer1.xml": foot}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


def page(title, subtitle, html, footer, word_url):
    e = escape
    word = f'<a href="{e(word_url)}">Download Word file</a>' if word_url else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{e(title)}</title><link rel="icon" href="/static/icon.svg"><link rel="stylesheet" href="/static/print.css"></head><body>
<nav><button id="print">Print or save as PDF</button>{word}</nav>
<article><h1 class="title">{e(title)}</h1><p class="sub">{e(subtitle)}</p>{html}<footer>{e(footer)}</footer></article>
<script src="/static/print.js"></script></body></html>"""
