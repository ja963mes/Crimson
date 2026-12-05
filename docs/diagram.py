"""Draw docs/architecture.png, the pipeline diagram used by docs/project-overview.md.

    python docs/diagram.py        (needs Pillow)

Edit the boxes below when the architecture changes, then re-run it and rebuild the Word copy
(docs/build_word.py).
"""
import math
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 2340, 1180
img = Image.new('RGB', (W, H), 'white')
d = ImageDraw.Draw(img)


def font(size, bold=False):
    names = (['calibrib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf'] if bold
             else ['calibri.ttf', 'arial.ttf', 'DejaVuSans.ttf'])
    for n in names:
        for base in ('C:/Windows/Fonts', '/usr/share/fonts/truetype/dejavu', ''):
            try:
                return ImageFont.truetype(os.path.join(base, n) if base else n, size)
            except OSError:
                pass
    return ImageFont.load_default()


FB, FS, FT = font(27, True), font(23), font(36, True)
INK, MUTED, LINE = (33, 37, 41), (90, 98, 106), (120, 128, 136)
PANEL, BOX, QUEUE, EXT, ACCENT = (245, 247, 250), (255, 255, 255), (232, 240, 254), (255, 248, 235), (26, 115, 232)


def box(x, y, w, h, title, lines=(), fill=BOX, dashed=False):
    if dashed:
        d.rectangle([x, y, x + w, y + h], fill=fill)
        for i in range(x, x + w, 16):
            d.line([(i, y), (min(i + 8, x + w), y)], fill=LINE, width=2)
            d.line([(i, y + h), (min(i + 8, x + w), y + h)], fill=LINE, width=2)
        for j in range(y, y + h, 16):
            d.line([(x, j), (x, min(j + 8, y + h))], fill=LINE, width=2)
            d.line([(x + w, j), (x + w, min(j + 8, y + h))], fill=LINE, width=2)
    else:
        d.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=fill, outline=LINE, width=2)
    d.text((x + w / 2, y + 14), title, font=FB, fill=INK, anchor='mt')
    for i, t in enumerate(lines):
        d.text((x + w / 2, y + 52 + i * 29), t, font=FS, fill=MUTED, anchor='mt')
    return x, y, w, h


def path(points, color=LINE, width=3):
    d.line(points, fill=color, width=width, joint='curve')
    (px, py), (qx, qy) = points[-2], points[-1]
    ang = math.atan2(qy - py, qx - px)
    for s in (-0.45, 0.45):
        d.line([(qx, qy), (qx - 17 * math.cos(ang + s), qy - 17 * math.sin(ang + s))], fill=color, width=width)


def label(x, y, lines, color=LINE):
    widths = [d.textlength(t, font=FS) for t in lines]
    w, h = max(widths) + 14, 29 * len(lines) + 8
    d.rectangle([x - w / 2, y - h / 2, x + w / 2, y + h / 2], fill='white')
    for i, t in enumerate(lines):
        d.text((x, y - h / 2 + 6 + i * 29), t, font=FS, fill=color, anchor='mt')


d.text((W / 2, 28), 'Crimson: how a certificate becomes a Scam Busters report', font=FT, fill=INK, anchor='mt')

# outside sources
box(30, 130, 320, 110, 'Certificate', ['Transparency logs'], fill=EXT, dashed=True)
box(30, 300, 320, 140, 'CertStream feed', ['outside service,', 'WebSocket, TCP 8080'], fill=EXT, dashed=True)
path([(190, 240), (190, 300)])

# broker
d.rounded_rectangle([410, 100, 900, 1110], radius=18, fill=PANEL, outline=LINE, width=2)
d.text((655, 116), 'Broker VM (RabbitMQ)', font=FB, fill=INK, anchor='mt')
b1 = box(450, 170, 410, 100, 'listen.py', ['reads every certificate update'])
q1 = box(450, 320, 410, 90, 'queue: urls', ['capped at 1 GiB'], fill=QUEUE)
b2 = box(450, 460, 410, 110, 'send.py  x2', ['keeps crypto-sounding names'])
q2 = box(450, 620, 410, 90, 'queue: incubation_queue', ['each name waits 12 hours'], fill=QUEUE)
q3 = box(450, 760, 410, 90, 'queue: cryptoscams', ['capped at 1,000,000 names'], fill=QUEUE)
st = box(450, 960, 410, 110, 'Archive disk (200 GB)', ['every result, log and page;', 'finished months packaged'])
path([(350, 370), (395, 370), (395, 220), (450, 220)])
for a, b in ((b1, q1), (q1, b2), (b2, q2), (q2, q3)):
    path([(655, a[1] + a[3]), (655, b[1])])

# workers
d.rounded_rectangle([1000, 100, 1960, 1110], radius=18, fill=PANEL, outline=LINE, width=2)
d.text((1480, 116), 'Worker VMs  x3  (VM1, VM2, VM3)', font=FB, fill=INK, anchor='mt')
w1 = box(1040, 170, 440, 100, 'recv.py  x2 per VM', ['takes one domain at a time'])
w2 = box(1040, 310, 440, 110, 'Fetch and screen', ['HTTPS page, at least 300 B', 'of text, content filter'])
w3 = box(1040, 460, 440, 110, 'Screenshot and OCR', ['snap Chromium + Tesseract,', 'content filter again'])
w4 = box(1040, 610, 440, 110, 'Classify', ['Ollama llama3.2:3b on the VM;', 'unsure pages go to OpenAI'])
w5 = box(1040, 760, 440, 140, 'Enrich and store', ['WHOIS, IP, IOCs, screenshot', 'in results/<SYSNO>/', 'and data/<SYSNO>/check/'])
for a, b in ((w1, w2), (w2, w3), (w3, w4), (w4, w5)):
    path([(1260, a[1] + a[3]), (1260, b[1])])

c1 = box(1520, 170, 400, 110, 'Daily crawler pass', ['03:00 / 08:00 / 11:00 UTC,', 'one slot per VM'])
c2 = box(1520, 320, 400, 140, 'feeder.py + crawler', ["reads this VM's confirmed sites;", 'signs up, logs in, opens', 'the deposit pages'])
c3 = box(1520, 500, 400, 100, 'Wallets', ['iocsearcher -> wallets.csv'])
c4 = box(1520, 640, 400, 110, 'submit_scambusters.py', ['verdict-A sites and wallets'])
for a, b in ((c1, c2), (c2, c3), (c3, c4)):
    path([(1720, a[1] + a[3]), (1720, b[1])])

# links between the VMs
path([(860, 805), (950, 805), (950, 220), (1040, 220)], color=ACCENT)
label(950, 520, ['AMQP', 'TCP 5672'], color=ACCENT)
path([(1040, 870), (975, 870), (975, 1015), (860, 1015)], color=ACCENT)
label(975, 960, ['rsync', 'SSH 22'], color=ACCENT)

# outside services used by the workers
box(2010, 320, 300, 140, 'Mailinator', ['sign-up e-mails'], fill=EXT, dashed=True)
box(2010, 640, 300, 110, 'Scam Busters', ['Google Form'], fill=EXT, dashed=True)
path([(1920, 390), (2010, 390)])
path([(1920, 695), (2010, 695)])

d.text((W / 2, 1130), 'Dashed boxes are outside services. OpenAI, the websites being checked, WHOIS and ip-api.com '
       'are outside services too.', font=FS, fill=MUTED, anchor='mt')

out = os.path.join(HERE, 'architecture.png')
img.save(out, optimize=True)
print('wrote', out, img.size)
