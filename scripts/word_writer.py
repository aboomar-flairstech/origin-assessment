"""Writes Word files with plain Python: no add-ons to install.

A .docx file is a zip of small XML files: the look (styles and list marks), then the text, tables and pictures.
"""

import re
import struct
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

TWIP = 635  # one twentieth of a point, in the units Word uses for pictures
TEXT_WIDTH = (11909 - 1368 * 2) * TWIP  # the page width less both margins
INCH = 914400
FORMATS = "http://schemas.openxmlformats.org"
DRAWING = f"{FORMATS}/drawingml/2006"
LINKS = f"{FORMATS}/officeDocument/2006/relationships"
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
NAMES = (f'xmlns:w="{FORMATS}/wordprocessingml/2006/main" xmlns:r="{LINKS}" xmlns:wp="{DRAWING}/wordprocessingDrawing"')
# Characters XML does not allow; one of them would make Word refuse the file.
NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


# ---------------------------------------------------------------- the look
def _style(name: str, shown: str, paragraph_look: str, text_look: str = "", next_style: str = "Normal") -> str:
    return (f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{shown}"/><w:basedOn w:val="Normal"/>'
            f'<w:next w:val="{next_style}"/><w:qFormat/><w:pPr>{paragraph_look}</w:pPr><w:rPr>{text_look}</w:rPr></w:style>')


def _heading(level: int, before: int, color: str, size: int, arabic_size: int) -> str:
    """Sizes are in half points and spaces in twentieths of a point, as Word stores them."""
    fonts = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="MS Gothic" w:cs="Times New Roman"/>'
    return _style(
        f"Heading{level}", f"heading {level}",
        f'<w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="120"/><w:outlineLvl w:val="{level - 1}"/>',
        f'{fonts}<w:b/><w:bCs/><w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{arabic_size}"/>')


def _list_style(name: str, shown: str, number: int) -> str:
    look = f'<w:numPr><w:numId w:val="{number}"/></w:numPr><w:contextualSpacing/>'
    return _style(name, shown, look, next_style=name)


def _list_marks(number: int, style: str, kind: str, mark: str, font: str = "") -> str:
    return (f'<w:abstractNum w:abstractNumId="{number}"><w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0">'
            f'<w:start w:val="1"/><w:numFmt w:val="{kind}"/><w:pStyle w:val="{style}"/><w:lvlText w:val="{mark}"/>'
            '<w:lvlJc w:val="left"/><w:pPr><w:tabs><w:tab w:val="num" w:pos="360"/></w:tabs>'
            f'<w:ind w:left="360" w:hanging="360"/></w:pPr>{font}</w:lvl></w:abstractNum>')


CELL_SPACE = ('<w:tblInd w:w="0" w:type="dxa"/>{lines}<w:tblCellMar><w:top w:w="0" w:type="dxa"/>'
              '<w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar>')
GRID_LINES = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
                     for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
STYLES = (
    f'{XML}<w:styles {NAMES}><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Cambria" w:hAnsi="Cambria" w:eastAsia="MS Mincho" w:cs="Arial"/><w:sz w:val="22"/>'
    '<w:szCs w:val="22"/><w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault><w:pPrDefault>'
    '<w:pPr><w:spacing w:after="200" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr>'
    '<w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>'
    '<w:color w:val="1F2333"/><w:sz w:val="22"/></w:rPr></w:style>'
    + _heading(1, 320, "1F2333", 34, 28) + _heading(2, 240, "4F46E5", 27, 26) + _heading(3, 240, "1F2333", 23, 22)
    + _list_style("ListBullet", "List Bullet", 1) + _list_style("ListNumber", "List Number", 5)
    + _style("Footer", "footer", '<w:tabs><w:tab w:val="center" w:pos="4680"/><w:tab w:val="right" w:pos="9360"/></w:tabs>'
             '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', next_style="Footer")
    + '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>'
    f'<w:tblPr>{CELL_SPACE.format(lines="")}</w:tblPr></w:style><w:style w:type="table" w:styleId="TableGrid">'
    '<w:name w:val="Table Grid"/><w:basedOn w:val="TableNormal"/><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>'
    f'</w:pPr><w:tblPr>{CELL_SPACE.format(lines=f"<w:tblBorders>{GRID_LINES}</w:tblBorders>")}</w:tblPr></w:style></w:styles>')
NUMBERING = (
    f"{XML}<w:numbering {NAMES}>" + _list_marks(7, "ListNumber", "decimal", "%1.")
    + _list_marks(8, "ListBullet", "bullet", "\uf0b7", '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol" w:hint="default"/></w:rPr>')
    + '<w:num w:numId="1"><w:abstractNumId w:val="8"/></w:num><w:num w:numId="5"><w:abstractNumId w:val="7"/></w:num></w:numbering>')
# Word 2010's layout rules, so that lines and pages break in the same places in every version of Word.
SETTINGS = (
    f'{XML}<w:settings {NAMES}><w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/><w:compat>'
    "<w:useFELayout/>" + "".join(
        f'<w:compatSetting w:name="{name}" w:uri="http://schemas.microsoft.com/office/word" w:val="{value}"/>'
        for name, value in (("compatibilityMode", 14), ("overrideTableStyleFontSizeAndJustification", 1),
                            ("enableOpenTypeFeatures", 1), ("doNotFlipMirrorIndents", 1))) + "</w:compat></w:settings>")
PAGE = ('<w:sectPr><w:footerReference w:type="default" r:id="footer"/><w:pgSz w:w="11909" w:h="16834"/><w:pgMar w:top="1296" '
        'w:right="1368" w:bottom="1296" w:left="1368" w:header="720" w:footer="720" w:gutter="0"/><w:cols w:space="720"/>'
        '<w:docGrid w:linePitch="360"/></w:sectPr>')
PARTS = {"styles": "styles", "numbering": "numbering", "settings": "settings", "footer": "footer1"}


# ---------------------------------------------------------------- text
def run(text: str, *, bold=None, italic=None, color: str = "", size: float = 0, mono: bool = False) -> str:
    """A piece of text with one look. Size is in points."""
    look = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>' if mono else ""
    for tag, on in (("b", bold), ("i", italic)):
        if on is not None:
            look += f"<w:{tag}/>" if on else f'<w:{tag} w:val="0"/>'
    look += f'<w:color w:val="{color}"/>' if color else ""
    look += f'<w:sz w:val="{int(size * 2)}"/>' if size else ""
    return f"<w:r>{f'<w:rPr>{look}</w:rPr>' if look else ''}{_text(text)}</w:r>"


def _text(text: str) -> str:
    out = ""
    for part in re.split(r"([\t\r\n])", NOT_XML.sub("", text)):
        if part == "\t":
            out += "<w:tab/>"
        elif part in ("\r", "\n"):
            out += "<w:br/>"
        elif part:
            keep = ' xml:space="preserve"' if part != part.strip() else ""
            out += f"<w:t{keep}>{escape(part)}</w:t>"
    return out


def paragraph(runs: str = "", *, style: str = "", after: int | None = None, center: bool = False,
              line_below: str = "") -> str:
    """A paragraph. `after` is the space below it in points; `line_below` is the colour of a rule under it."""
    props = f'<w:pStyle w:val="{style}"/>' if style else ""
    if line_below:
        props += (f'<w:pBdr><w:bottom w:val="single" w:sz="12" w:space="4" w:color="{line_below}"/></w:pBdr>')
    props += f'<w:spacing w:after="{after * 20}"/>' if after is not None else ""
    props += '<w:jc w:val="center"/>' if center else ""
    inner = (f"<w:pPr>{props}</w:pPr>" if props else "") + runs
    return f"<w:p>{inner}</w:p>" if inner else "<w:p/>"


# ---------------------------------------------------------------- tables
def table(rows: list[list[tuple[str, str]]], *, grid: bool) -> str:
    """A table. Each cell is (paragraph, background colour); `grid` draws lines and repeats the first row."""
    columns = len(rows[0])
    width = round(TEXT_WIDTH // columns / TWIP)
    out = "<w:tbl><w:tblPr>"
    out += '<w:tblStyle w:val="TableGrid"/>' if grid else ""
    out += '<w:tblW w:type="auto" w:w="0"/>' + ('<w:jc w:val="center"/>' if grid else "")
    out += ('<w:tblLook w:firstColumn="1" w:firstRow="1" w:lastColumn="0" w:lastRow="0" w:noHBand="0" '
            'w:noVBand="1" w:val="04A0"/></w:tblPr><w:tblGrid>')
    out += f'<w:gridCol w:w="{width}"/>' * columns + "</w:tblGrid>"
    for index, row in enumerate(rows):
        out += "<w:tr>" + ('<w:trPr><w:tblHeader w:val="true"/></w:trPr>' if grid and index == 0 else "")
        for content, fill in row:
            shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
            out += f'<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="{width}"/>{shade}</w:tcPr>{content}</w:tc>'
        out += "</w:tr>"
    return out + "</w:tbl>"


# ---------------------------------------------------------------- pictures
def read_png(data: bytes) -> tuple[int, int, list[bytes]]:
    """Width, height and the RGB rows of a screenshot: 8 bits per colour, not interlaced."""
    width, height, depth, kind, _, _, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if depth != 8 or kind not in (2, 6) or interlace:
        raise ValueError("unexpected picture format")
    packed, at = b"", 8
    while at < len(data):
        size = struct.unpack(">I", data[at : at + 4])[0]
        if data[at + 4 : at + 8] == b"IDAT":
            packed += data[at + 8 : at + 8 + size]
        at += size + 12
    raw, step = zlib.decompress(packed), 3 if kind == 2 else 4
    length = width * step
    rows, above = [], bytes(length)
    for y in range(height):
        start = y * (length + 1)
        above = _unfilter(raw[start], raw[start + 1 : start + 1 + length], above, step)
        rows.append(above)
    if step == 4:
        rows = [_without_alpha(row, width) for row in rows]
    return width, height, rows


def _without_alpha(row: bytes, width: int) -> bytes:
    out = bytearray(width * 3)
    for channel in range(3):
        out[channel::3] = row[channel::4]
    return bytes(out)


def _unfilter(kind: int, line: bytes, above: bytes, step: int) -> bytes:
    """Undo one row's PNG filter. An all-zero row is the common case (white space) and is quick."""
    if kind == 0:
        return line
    if kind == 2 and not any(line):
        return above
    row = bytearray(line)
    for i in range(len(row)):
        left = row[i - step] if i >= step else 0
        up = above[i]
        if kind == 1:
            guess = left
        elif kind == 2:
            guess = up
        elif kind == 3:
            guess = (left + up) // 2
        else:
            corner = above[i - step] if i >= step else 0
            a, b, c = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
            guess = left if a <= b and a <= c else up if b <= c else corner
        row[i] = (row[i] + guess) & 255
    return bytes(row)


def crop_png(data: bytes, pad: int = 16) -> tuple[bytes, int, int] | None:
    """The picture without its white margins, with its new size; None when it is blank."""
    width, height, rows = read_png(data)
    white = b"\xff" * (width * 3)
    inked = [y for y, row in enumerate(rows) if row != white]
    if not inked:
        return None
    left = min(width * 3 - len(rows[y].lstrip(b"\xff")) for y in inked) // 3
    right = max(len(rows[y].rstrip(b"\xff")) + 2 for y in inked) // 3
    left, right = max(0, left - pad), min(width, right + pad)
    top, bottom = max(0, inked[0] - pad), min(height, inked[-1] + 1 + pad)
    body = b"".join(b"\x00" + row[left * 3 : right * 3] for row in rows[top:bottom])
    head = struct.pack(">IIBBBBB", right - left, bottom - top, 8, 2, 0, 0, 0)
    chunks = ((b"IHDR", head), (b"IDAT", zlib.compress(body, 9)), (b"IEND", b""))
    out = b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(part)) + name + part + struct.pack(">I", zlib.crc32(name + part))
        for name, part in chunks)
    return out, right - left, bottom - top


# ---------------------------------------------------------------- the file
CONTENT_TYPES = (
    f'{XML}<Types xmlns="{FORMATS}/package/2006/content-types"><Default Extension="png" ContentType="image/png"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    f'<Override PartName="/word/document.xml" ContentType="{WORD_TYPE}.document.main+xml"/>'
    + "".join(f'<Override PartName="/word/{file}.xml" ContentType="{WORD_TYPE}.{name}+xml"/>' for name, file in PARTS.items())
    + "</Types>")


def _relationships(links: str) -> str:
    return f'{XML}<Relationships xmlns="{FORMATS}/package/2006/relationships">{links}</Relationships>'


class WordFile:
    """Collects the body of one document, then saves it."""

    def __init__(self, title: str, footer: str) -> None:
        self.title, self.footer = title, footer
        self.body: list[str] = []
        self.pictures: dict[bytes, str] = {}
        self.shown = 0

    def add(self, xml: str) -> None:
        self.body.append(xml)

    def add_picture(self, png: bytes, size: tuple[int, int], name: str, inches: float) -> None:
        """A centred picture, `inches` wide. The same picture twice is stored once."""
        name = self.pictures.setdefault(png, name)
        rel = list(self.pictures).index(png) + 1
        self.shown += 1
        wide = int(inches * INCH)
        native = [int(side / 72 * INCH) for side in size]
        high = round(native[1] * (float(wide) / float(native[0])))
        self.add(paragraph(
            f'<w:r><w:drawing><wp:inline xmlns:a="{DRAWING}/main" xmlns:pic="{DRAWING}/picture">'
            f'<wp:extent cx="{wide}" cy="{high}"/><wp:docPr id="{self.shown}" name="Picture {self.shown}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic><a:graphicData uri="{DRAWING}/picture"><pic:pic><pic:nvPicPr>'
            f'<pic:cNvPr id="0" name={quoteattr(name)}/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:embed="picture{rel}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>'
            f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{wide}" cy="{high}"/></a:xfrm><a:prstGeom prst="rect"/>'
            "</pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>", center=True))

    def _footer(self) -> str:
        look = '<w:rPr><w:color w:val="6B7280"/><w:sz w:val="17"/></w:rPr>'
        pieces = ('<w:fldChar w:fldCharType="begin"/>', '<w:instrText xml:space="preserve">PAGE</w:instrText>',
                  '<w:fldChar w:fldCharType="end"/>')
        runs = run(f"{self.footer}  ·  Page ", color="6B7280", size=8.5)
        runs += "".join(f"<w:r>{look}{piece}</w:r>" for piece in pieces)
        return f"{XML}<w:ftr {NAMES}>{paragraph(runs, style='Footer', center=True)}</w:ftr>"

    def _links(self) -> str:
        links = [(name, name, f"{file}.xml") for name, file in PARTS.items()]
        links += [(f"picture{i}", "image", f"media/image{i}.png") for i in range(1, len(self.pictures) + 1)]
        return _relationships("".join(
            f'<Relationship Id="{name}" Type="{LINKS}/{kind}" Target="{target}"/>' for name, kind, target in links))

    def save(self, path: Path) -> None:
        properties = f"{FORMATS}/package/2006/metadata/core-properties"
        files = {
            "[Content_Types].xml": CONTENT_TYPES,
            "_rels/.rels": _relationships(
                f'<Relationship Id="document" Type="{LINKS}/officeDocument" Target="word/document.xml"/>'
                f'<Relationship Id="about" Type="{FORMATS}/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'),
            "docProps/core.xml": f'{XML}<cp:coreProperties xmlns:cp="{properties}" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                                 f"<dc:title>{escape(NOT_XML.sub('', self.title))}</dc:title><dc:creator>FlairsTech</dc:creator></cp:coreProperties>",
            "word/document.xml": f"{XML}<w:document {NAMES}><w:body>{''.join(self.body)}{PAGE}</w:body></w:document>",
            "word/_rels/document.xml.rels": self._links(),
            "word/styles.xml": STYLES,
            "word/numbering.xml": NUMBERING,
            "word/settings.xml": SETTINGS,
            "word/footer1.xml": self._footer(),
        }
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
            for name, text in files.items():
                package.writestr(name, text.encode("utf-8"))
            for index, png in enumerate(self.pictures, 1):
                package.writestr(f"word/media/image{index}.png", png)
