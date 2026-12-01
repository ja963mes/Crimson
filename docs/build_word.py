#!/usr/bin/env python3
"""Build the private Word copy of the Crimson guide from docs/project-overview.md.

    python docs/build_word.py PRIVATE_VALUES.md OUT.docx
    python docs/build_word.py --public OUT.docx      (no private values: keeps the placeholders)

docs/project-overview.md is the master copy and holds no private details. The Word copy fills them
in from a private values file kept OUTSIDE this repository (never commit it):

    # comment lines and blank lines are ignored
    BROKER_IP=...            VM1_IP=...  VM2_IP=...  VM3_IP=...  CERTSTREAM_IP=...
    SCAMBUSTERS_FORM_ID=...
    OWNER=...  PROF=...  BENNY=...  KEYS=...        (the <!--p:KEY-->public text<!--/p--> markers)
    ===APPENDIX===
    ## Private appendix
    ...Markdown appended to the end of the Word copy (contacts, accounts, credentials)...

Address placeholders such as `<BROKER_IP>` are filled in prose and tables only; command blocks are
copied as written. The page styles come from docs/word-template.docx. Only the standard library is
needed.
"""
import re
import struct
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
MASTER = HERE / 'project-overview.md'
TEMPLATE = HERE / 'word-template.docx'
LIVE_KEYS = ('BROKER_IP', 'VM1_IP', 'VM2_IP', 'VM3_IP', 'CERTSTREAM_IP', 'SCAMBUSTERS_FORM_ID')
PAGE_DXA = 9360            # 6.5 in of text width
EMU_PER_DXA = 635


def read_private(path):
    values, appendix = {}, ''
    if path is None:
        return values, appendix
    text = Path(path).read_text(encoding='utf-8')
    head, _, appendix = text.partition('===APPENDIX===')
    for line in head.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            values[k.strip()] = v.strip()
    return values, appendix


def inline(text, values):
    """Markdown inline text -> plain text for Word: private markers, live placeholders, backticks."""
    text = re.sub(r'<!--p:(\w+)-->(.*?)<!--/p-->', lambda m: values.get(m.group(1), m.group(2)), text)
    if values:
        for k in LIVE_KEYS:
            if values.get(k):
                text = text.replace(f'<{k}>', values[k])
    text = text.replace('`', '').replace('\\*', '*')
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    return text


def parse(md):
    """Blocks: (h1..h4, text) | (code, [lines]) | (table, [[cells]]) | (image, path) | (p, text)."""
    blocks, para, code, table = [], [], None, None

    def flush():
        nonlocal para, table
        if para:
            blocks.append(('p', ' '.join(para))); para = []
        if table:
            blocks.append(('table', table)); table = None

    for line in md.split('\n'):
        if code is not None:
            if line.startswith('```'):
                blocks.append(('code', code)); code = None
            else:
                code.append(line)
            continue
        if line.startswith('```'):
            flush(); code = []
            continue
        if '<!--repo-only-->' in line:
            flush()
            continue
        s = line.strip()
        if s.startswith('|'):
            if para:
                blocks.append(('p', ' '.join(para))); para = []
            cells = [c.strip() for c in s.strip('|').split('|')]
            if all(re.fullmatch(r':?-{3,}:?', c) for c in cells):
                continue
            table = (table or []) + [cells]
            continue
        m = re.match(r'^(#{1,4}) (.*)$', line)
        if m:
            flush(); blocks.append((f'h{len(m.group(1))}', m.group(2)))
            continue
        m = re.fullmatch(r'!\[[^\]]*\]\(([^)]+)\)', s)
        if m:
            flush(); blocks.append(('image', m.group(1)))
            continue
        if not s:
            flush()
            continue
        if s.startswith('- ') or re.match(r'^\d+\. ', s):
            flush(); para = ['• ' + s[2:] if s.startswith('- ') else s]
            continue
        if table:
            flush()
        para.append(s)
    flush()
    return blocks


class Doc:
    def __init__(self, rels):
        self.rels, self.out, self.extra_files, self.ids = rels, [], {}, 100

    def rid(self, rel_type, target, external=False):
        for rid, t in re.findall(r'Id="(rId\d+)"[^>]*?Target="([^"]+)"', self.rels):
            if t == target:
                return rid
        n = max(int(i) for i in re.findall(r'Id="rId(\d+)"', self.rels)) + 1
        mode = ' TargetMode="External"' if external else ''
        self.rels = self.rels.replace('</Relationships>', f'<Relationship Id="rId{n}" Type="http://schemas.'
                                      f'openxmlformats.org/officeDocument/2006/relationships/{rel_type}" '
                                      f'Target="{escape(target)}"{mode}/></Relationships>')
        return f'rId{n}'

    @staticmethod
    def run(text, rpr=''):
        return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'

    def heading(self, level, text):
        if level == 1:
            self.out.append('<w:p><w:pPr><w:pStyle w:val="Title"/><w:jc w:val="center"/><w:rPr><w:sz w:val="36"/>'
                            f'<w:szCs w:val="36"/></w:rPr></w:pPr>{self.run(text)}</w:p>')
        elif level == 2:
            self.out.append('<w:p><w:pPr><w:pStyle w:val="Heading1"/><w:pageBreakBefore/><w:jc w:val="center"/>'
                            f'<w:rPr><w:sz w:val="36"/><w:szCs w:val="36"/></w:rPr></w:pPr>{self.run(text)}</w:p>')
        elif level == 3:
            brk = '<w:pageBreakBefore/>' if text.startswith('Phase ') else ''
            self.out.append(f'<w:p><w:pPr><w:pStyle w:val="Heading2"/>{brk}</w:pPr>{self.run(text)}</w:p>')
        else:
            self.out.append(f'<w:p><w:pPr><w:pStyle w:val="Heading3"/></w:pPr>{self.run(text)}</w:p>')

    def code(self, lines):
        for i, line in enumerate(lines):
            ppr = ('<w:pPr><w:pStyle w:val="CrimsonCommand"/>' + ('<w:keepNext/>' if i < len(lines) - 1 else '') +
                   '<w:shd w:val="clear" w:color="auto" w:fill="F2F4F7"/>' +
                   ('<w:spacing w:before="100"/>' if i == 0 else '') + '</w:pPr>')
            self.out.append(f'<w:p>{ppr}{self.run(line) if line else ""}</w:p>')

    def para(self, text, after_code):
        ppr = '<w:pPr><w:spacing w:before="140"/></w:pPr>' if after_code else '<w:pPr/>'
        m = re.fullmatch(r'(.+?): (https?://\S+)', text)
        if m:   # "Label: URL" -> the label, then the address as a link, so it survives printing
            rpr = '<w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/></w:rPr>'
            link = self.rid('hyperlink', m.group(2), external=True)
            self.out.append(f'<w:p>{ppr}{self.run(m.group(1) + ": ")}'
                            f'<w:hyperlink r:id="{link}">{self.run(m.group(2), rpr)}</w:hyperlink></w:p>')
        else:
            self.out.append(f'<w:p>{ppr}{self.run(text)}</w:p>')

    def table(self, rows):
        ncol = max(len(r) for r in rows)
        rows = [r + [''] * (ncol - len(r)) for r in rows]
        # Every column is at least as wide as its longest word (about 110 dxa a character at 10 pt, plus
        # the cell margins); the rest of the page width is shared out by how much text each column holds.
        longest = [max((len(w) for r in rows for w in r[c].split()), default=4) for c in range(ncol)]
        base = [n * 110 + 220 for n in longest]
        if sum(base) >= PAGE_DXA:
            widths = [int(PAGE_DXA * b / sum(base)) for b in base]
        else:
            weight = [min(60, max(len(r[c]) for r in rows)) for c in range(ncol)]
            spare = PAGE_DXA - sum(base)
            widths = [b + int(spare * w / sum(weight)) for b, w in zip(base, weight)]
        widths[-1] += PAGE_DXA - sum(widths)
        border = ''.join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="BFC5CC"/>'
                         for s in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'))
        xml = [f'<w:tbl><w:tblPr><w:tblW w:w="{PAGE_DXA}" w:type="dxa"/><w:tblBorders>{border}</w:tblBorders>'
               '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="90" w:type="dxa"/>'
               '<w:bottom w:w="40" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
               + ''.join(f'<w:gridCol w:w="{w}"/>' for w in widths) + '</w:tblGrid>']
        for i, r in enumerate(rows):
            head = i == 0
            xml.append('<w:tr>' + ('<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>' if head else '<w:trPr><w:cantSplit/></w:trPr>'))
            for c, cell in enumerate(r):
                shd = '<w:shd w:val="clear" w:color="auto" w:fill="F2F4F7"/>' if head else ''
                rpr = '<w:rPr>' + ('<w:b/>' if head else '') + '<w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr>'
                xml.append(f'<w:tc><w:tcPr><w:tcW w:w="{widths[c]}" w:type="dxa"/>{shd}</w:tcPr><w:p><w:pPr>'
                           f'<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
                           f'{self.run(cell, rpr) if cell else ""}</w:p></w:tc>')
            xml.append('</w:tr>')
        xml.append('</w:tbl><w:p><w:pPr><w:spacing w:before="0" w:after="60"/></w:pPr></w:p>')
        self.out.append(''.join(xml))

    def image(self, path):
        data = path.read_bytes()
        w_px, h_px = struct.unpack('>II', data[16:24])
        name = f'media/{path.name}'
        self.extra_files[f'word/{name}'] = data
        rid = self.rid('image', name)
        cx = PAGE_DXA * EMU_PER_DXA
        cy = int(cx * h_px / w_px)
        self.ids += 1
        a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        pic = 'http://schemas.openxmlformats.org/drawingml/2006/picture'
        self.out.append(
            f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{self.ids}" name="{escape(path.name)}"/>'
            f'<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="{a}" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic xmlns:a="{a}"><a:graphicData uri="{pic}"><pic:pic xmlns:pic="{pic}"><pic:nvPicPr>'
            f'<pic:cNvPr id="{self.ids}" name="{escape(path.name)}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm>'
            f'<a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'</pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')


def build(private_path, out_path):
    values, appendix = read_private(private_path)
    md = MASTER.read_text(encoding='utf-8')
    if appendix.strip():
        md = md.rstrip('\n') + '\n\n' + appendix.strip('\n') + '\n'
    z = zipfile.ZipFile(TEMPLATE)
    doc_xml = z.read('word/document.xml').decode('utf-8')
    head = doc_xml[:doc_xml.index('<w:body>') + len('<w:body>')]
    sect = re.search(r'<w:sectPr[ >].*?</w:sectPr>', doc_xml, flags=re.S).group(0)
    d = Doc(z.read('word/_rels/document.xml.rels').decode('utf-8'))
    prev = None
    for kind, payload in parse(md):
        if kind[0] == 'h':
            d.heading(int(kind[1]), inline(payload, values))
        elif kind == 'code':
            d.code(payload)
        elif kind == 'table':
            d.table([[inline(c, values) for c in row] for row in payload])
        elif kind == 'image':
            d.image(HERE / payload)
        else:
            d.para(inline(payload, values), prev == 'code')
        prev = kind
    types = z.read('[Content_Types].xml').decode('utf-8')
    if 'Extension="png"' not in types:
        types = types.replace('<Default ', '<Default Extension="png" ContentType="image/png"/><Default ', 1)
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as o:
        for item in z.infolist():
            if item.filename.endswith('/'):
                continue
            data = z.read(item.filename)
            if item.filename == 'word/document.xml':
                data = (head + ''.join(d.out) + sect + '</w:body></w:document>').encode('utf-8')
            elif item.filename == 'word/_rels/document.xml.rels':
                data = d.rels.encode('utf-8')
            elif item.filename == '[Content_Types].xml':
                data = types.encode('utf-8')
            o.writestr(item.filename, data)
        for name, data in d.extra_files.items():
            o.writestr(name, data)
    print(f'wrote {out_path}: {len(d.out)} blocks' + ('' if values else ' (no private values: placeholders kept)'))


if __name__ == '__main__':
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == '--public':
        build(None, args[1])
    elif len(args) == 2:
        build(args[0], args[1])
    else:
        sys.exit(__doc__)
