#!/usr/bin/env python3
"""Crimson's archive job on a worker VM (VM1-3). See docs/project-overview.md, "The archive".

The broker VM's 200 GB disk (CRIMSON_ARCHIVE_DIR, default /home/ubuntu/storage/crimson-archive)
is Crimson's archive. A worker fills it in three ways:

  live     recv.py rsyncs data/<SYSNO>/check/ and results/<SYSNO>/ after every confirmed site.
  copy     `crimson_archive.py copy` copies what the live sync never sends: finished days of
           logs/, screenshots of confirmed sites that never reached check/ (the worker timed out
           before copying them), and the crawler's output and state files. It also re-sends
           finished days of check/ and results/, in case a live sync failed.
  archive  `crimson_archive.py archive` runs the copy, then turns every month that ended more
           than a day ago and is still on this VM into packages: one per instance, one for the
           crawler, and one for logs that belong to no instance. Screenshots become lossless
           WebP, checked pixel for pixel against the PNG (a page WebP cannot hold, taller or wider
           than 16,383 px, stays PNG); text is compressed with zstd; a manifest lists the SHA-256
           of every original file. Each package is uploaded, and the broker checks it against its
           daily copies (archive_broker.py verify). Only then is the month deleted here and the
           broker told to drop its daily copies, so the package becomes the archive's copy of that
           month. A failure deletes nothing, and the next run tries again.

crimson-archive.timer runs `archive` every day. A finished month is packaged from the worker's
package day (CRIMSON_ARCHIVE_PACKAGE_DAY, default 2; the live workers use the 2nd, 3rd and 4th, so
the broker receives and checks one worker's packages a day).

The month of an instance's files is the New York date in their folder or file name, as recv.py
names them. The month of crawler output is the UTC date it was last written.

Usage: crimson_archive.py copy [--dry-run]
       crimson_archive.py archive [--dry-run] [--month YYYY-MM] [--only NAME]
"""
import argparse
import datetime
import fcntl
import filecmp
import fnmatch
import hashlib
import io
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from zoneinfo import ZoneInfo

from crimson_settings import setting

SRC = '/home/ubuntu/crimson/src'
CRAWLER = os.path.join(SRC, 'authentication_crawling')
STATE = os.path.join(SRC, 'archive_state')
STAGING = '/home/ubuntu/crimson/archive-staging'
BROKER = setting('BROKER_IP', required=True)   # from the settings file (crimson_settings.py)
REMOTE = f'ubuntu@{BROKER}'
KEY = '/home/ubuntu/.ssh/id_ed25519'
ARCH = os.environ.get('CRIMSON_ARCHIVE_DIR', '/home/ubuntu/storage/crimson-archive').rstrip('/')
BROKER_TOOL = '/home/ubuntu/crimson/src/archive_broker.py'
# A known_hosts of its own: the workers' shared one has held an outdated broker key since
# October 2026, and ssh's warning about it would mix into the broker's answers.
SSH = ['ssh', '-i', KEY, '-o', f'UserKnownHostsFile={STATE}/known_hosts', '-o', 'StrictHostKeyChecking=no',
       '-o', 'LogLevel=ERROR', '-o', 'ConnectTimeout=20', '-o', 'BatchMode=yes',
       '-o', 'ServerAliveInterval=30', '-o', 'ServerAliveCountMax=4']
NY = ZoneInfo('America/New_York')
HOST = socket.gethostname()
# Day folders directly under logs/ belong to no instance (VM1 ran send.py itself in early
# October 2026). They go to logs/vmlogs-<host>/ in the archive and get a package of their own.
VMLOGS = f'vmlogs-{HOST}'
DAY = re.compile(r'^\d{6}$')
DAY_GLOB = '[0-9][0-9][0-9][0-9][0-9][0-9]'
RESULTS_LOG = re.compile(r'^results\.log\.(\d{6})$')
WEBP_MAX = 16383
# Screenshots converted at once, at most. The job runs at nice 10, so recv.py and Ollama keep
# priority on the CPUs these use; two CPUs stay free anyway.
CONVERTERS = max(1, min(6, (os.cpu_count() or 4) - 2))
# Memory: a conversion peaks at 29-37 bytes per pixel plus the process itself (measured Dec 5 2026
# on November's largest pages: 2.57 GB for a 9917x8966 page, 0.95 GB for a 1904x16311 crawler page).
# Six large pages at once broke the unit's MemoryMax=4G, so conversions start only while their
# estimated total stays within CONVERT_BUDGET, which leaves room for this process and idle workers.
# A page that alone needs more stays PNG (the 9917x8966 one is a 0.8 MB PNG).
# Day of the month from which the month before is packaged, 2 to 28. install-worker.sh
# --package-day sets it in a drop-in for crimson-archive.service; VM1 uses 2, VM2 3 and VM3 4,
# because the broker's checks slow its URL filters (December 5, 2026: urls grew to 680,000 while
# three workers' packages arrived at once).
PACKAGE_DAY = os.environ.get('CRIMSON_ARCHIVE_PACKAGE_DAY', '2')
CONVERT_BASE = 100 << 20
CONVERT_BYTES_PER_PIXEL = 36
CONVERT_BUDGET = 3 << 30
IMAGE_KINDS = ('check', 'screenshot-only', 'crawler')
# Kinds whose originals are deleted once the broker has verified the package. 'snapshot' files are
# the crawler's running state: copied into every crawler package, never deleted.
DELETABLE = ('check', 'screenshot-only', 'screenshot-dup', 'text', 'crawler')
MANIFEST_FIELDS = ['kind', 'path', 'size', 'mtime', 'sha256', 'member', 'member_sha256', 'pixels', 'twin']
# Crawler state and running records: copied daily, snapshotted into each crawler package.
CRAWLER_SNAPSHOT = ['wallets.csv', 'scambusters_submitted.csv', 'scambusters_review.csv',
                    'fed_domains.txt', 'urls.txt', 'crawled_urls.txt', 'mailinator_usage.json',
                    'iocs_results', 'iocs_results.log', 'iocs_timeouts.log', 'hyip_evidence.json',
                    'list.txt', 'logs/logfile.log']
# Code, code backups and caches are never copied (the repository holds the code).
CRAWLER_RSYNC_EXCLUDES = ['__pycache__/', '*.py', '*.pyc', '*.sh', '*.py.bak*', '*.sh.bak*',
                          '*.py.save', '*.tmp', '*.lock', '/requirements.txt', '/hyip_features.json',
                          '/other/', '/downloaded_files/', '/.rsync-partial/']
# The same rules for files inside the crawler's output folders, so a package never holds a file
# the broker has no daily copy of.
CRAWLER_SKIP = ('*.py', '*.pyc', '*.sh', '*.py.bak*', '*.sh.bak*', '*.py.save', '*.tmp', '*.lock')


def log(msg):
    print(msg, flush=True)


def now_ny():
    return datetime.datetime.now(NY)


def utc_month(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime('%y%m')


def month_name(yymm):
    return f'20{yymm[:2]}-{yymm[2:]}'


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def listdir(path):
    try:
        return sorted(os.listdir(path))
    except (FileNotFoundError, NotADirectoryError):
        return []


def walk_files(top):
    out = []
    for root, dirs, files in os.walk(top):
        dirs.sort()
        for name in sorted(files):
            out.append(os.path.join(root, name))
    return out


def run(cmd, timeout=None, input_bytes=None):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, input=input_bytes)


def rsync(sources, dest, extra=(), dry=False, files_from=None):
    """Copy to the broker. --mkpath creates missing folders; on an unmounted archive disk the
    folder underneath is immutable, so this fails instead of filling the broker's system disk."""
    cmd = ['rsync', '-a', '--itemize-changes', '--mkpath', '--timeout=300', '--partial-dir=.rsync-partial',
           '-e', ' '.join(SSH)]
    if dry:
        cmd.append('-n')
    cmd += list(extra)
    if files_from:
        cmd.append(f'--files-from={files_from}')
    cmd += list(sources) + [f'{REMOTE}:{dest}']
    for attempt in range(3):
        try:
            r = run(cmd, timeout=6 * 3600)
        except subprocess.TimeoutExpired:
            log(f'    rsync to {dest} did not finish within 6 h')
            return False
        if r.returncode == 0:
            n = sum(1 for line in r.stdout.decode(errors='replace').splitlines() if line[:2] in ('<f', '>f'))
            log(f'    -> {dest}: {n} file(s) {"would be copied (dry run)" if dry else "copied"}')
            return True
        err = r.stderr.decode(errors='replace').strip()[-400:]
        log(f'    rsync to {dest} failed (exit {r.returncode}, attempt {attempt + 1}): {err}')
        if r.returncode not in (10, 12, 30, 35, 255):   # retry only connection-type failures
            break
        time.sleep(30)
    return False


def broker(args, timeout=6 * 3600):
    """Run archive_broker.py on the broker; return (exit code, stdout, stderr)."""
    cmd = SSH + [REMOTE, '/usr/bin/python3', BROKER_TOOL, '--archive', ARCH] + list(args)
    out = err = ''
    for attempt in range(3):
        try:
            r = run(cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, '', f'no answer from the broker within {timeout} s'
        out, err = r.stdout.decode(errors='replace'), r.stderr.decode(errors='replace')
        if r.returncode != 255:
            return r.returncode, out, err
        log(f'    ssh to the broker failed (attempt {attempt + 1}): {err.strip()[-300:]}')
        time.sleep(30)
    return 255, out, err


def same_file(a, b):
    try:
        return os.path.getsize(a) == os.path.getsize(b) and filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def lock():
    os.makedirs(STATE, exist_ok=True)
    fd = open(os.path.join(STATE, 'lock'), 'w')
    fcntl.flock(fd, fcntl.LOCK_EX)    # never two runs at once
    return fd


# ---------------------------------------------------------------------------------- daily copy

def finished_days(src, dest, today, dry):
    """Copy the finished day folders (YYMMDD) directly under src."""
    return rsync([src + '/'], dest, extra=[f'--exclude=/{today}/', f'--include=/{DAY_GLOB}/***', '--exclude=*'],
                 dry=dry)


def unpaired_screenshots(inst, days):
    """Screenshots of confirmed sites with no identical copy in check/ (recv.py timed out before
    copying). Paths relative to data/<inst>/screenshots/."""
    sdir = os.path.join(SRC, 'data', inst, 'screenshots')
    cdir = os.path.join(SRC, 'data', inst, 'check')
    out = []
    for day in days:
        for f in walk_files(os.path.join(sdir, day)):
            rel = os.path.relpath(f, sdir)
            if not same_file(f, os.path.join(cdir, rel)):
                out.append(rel)
    return out


def copy_daily(dry=False):
    today = now_ny().strftime('%y%m%d')
    ok = True
    log(f'== daily copy to {BROKER}:{ARCH} (finished days are before {today})')
    logs = os.path.join(SRC, 'logs')
    for inst in listdir(logs):
        src = os.path.join(logs, inst)
        if DAY.match(inst) or not os.path.isdir(src):
            continue
        days = [d for d in listdir(src) if DAY.match(d) and d < today]
        if days:
            log(f'  logs/{inst}: {len(days)} finished day(s), {days[0]}..{days[-1]}')
            ok &= finished_days(src, f'{ARCH}/logs/{inst}/', today, dry)
    top = [d for d in listdir(logs) if DAY.match(d) and d < today and os.path.isdir(os.path.join(logs, d))]
    if top:
        log(f'  logs/ outside any instance: {len(top)} day(s), {top[0]}..{top[-1]}')
        ok &= finished_days(logs, f'{ARCH}/logs/{VMLOGS}/', today, dry)
    for inst in listdir(os.path.join(SRC, 'data')):
        cdir = os.path.join(SRC, 'data', inst, 'check')
        if any(DAY.match(d) and d < today for d in listdir(cdir)):
            log(f'  data/{inst}/check: finished days (only what a live sync missed is copied)')
            ok &= finished_days(cdir, f'{ARCH}/data/{inst}/check/', today, dry)
    for inst in listdir(os.path.join(SRC, 'results')):
        rdir = os.path.join(SRC, 'results', inst)
        if any(RESULTS_LOG.match(n) and n[-6:] < today for n in listdir(rdir)):
            log(f'  results/{inst}: finished days (only what a live sync missed is copied)')
            ok &= rsync([rdir + '/'], f'{ARCH}/results/{inst}/',
                        extra=[f'--exclude=/results.log.{today}', f'--include=/results.log.{DAY_GLOB}', '--exclude=*'],
                        dry=dry)
    done_dir = os.path.join(STATE, 'unpaired-done')
    os.makedirs(done_dir, exist_ok=True)
    for inst in listdir(os.path.join(SRC, 'data')):
        sdir = os.path.join(SRC, 'data', inst, 'screenshots')
        if not os.path.isdir(sdir):
            continue
        done_file = os.path.join(done_dir, inst)
        done = set(open(done_file).read().split()) if os.path.exists(done_file) else set()
        days = [d for d in listdir(sdir) if DAY.match(d) and d < today and d not in done]
        if not days:
            continue
        rels = unpaired_screenshots(inst, days)
        log(f'  data/{inst}/screenshots: {len(days)} new finished day(s), {len(rels)} screenshot(s) with no check/ copy')
        good = True
        if rels:
            with tempfile.NamedTemporaryFile('w', delete=False) as tf:
                tf.write('\n'.join(rels) + '\n')
            try:
                good = rsync([sdir + '/'], f'{ARCH}/data/{inst}/screenshots-only/', dry=dry, files_from=tf.name)
            finally:
                os.unlink(tf.name)
        ok &= good
        if good and not dry:
            with open(done_file, 'a') as f:
                f.write(''.join(d + '\n' for d in days))
    if os.path.isdir(CRAWLER):
        log('  crawler output and state')
        ok &= rsync([CRAWLER + '/'], f'{ARCH}/crawler/{HOST}/',
                    extra=[f'--exclude={p}' for p in CRAWLER_RSYNC_EXCLUDES], dry=dry)
    log(f'== daily copy {"OK" if ok else "FAILED"}')
    return ok


# ----------------------------------------------------------------------------- monthly packages

class Item:
    __slots__ = ('kind', 'path', 'twin')

    def __init__(self, kind, path, twin=''):
        self.kind, self.path, self.twin = kind, path, twin


def instance_items(cur, only_month=None, only_name=None):
    """{yymm: {package: [Item]}} for every finished month on this VM, or only the month and
    package asked for (comparing screenshots reads every file, so the rest is not looked at).
    Paths relative to SRC."""
    plan = {}

    def wanted(yymm, name):
        return yymm < cur and (not only_month or month_name(yymm) == only_month) and (not only_name or name == only_name)

    def add(yymm, name, item):
        plan.setdefault(yymm, {}).setdefault(name, []).append(item)

    for inst in listdir(os.path.join(SRC, 'data')):
        cdir = os.path.join(SRC, 'data', inst, 'check')
        sdir = os.path.join(SRC, 'data', inst, 'screenshots')
        for day in listdir(cdir):
            if DAY.match(day) and wanted(day[:4], inst):
                for f in walk_files(os.path.join(cdir, day)):
                    add(day[:4], inst, Item('check', os.path.relpath(f, SRC)))
        for day in listdir(sdir):
            if DAY.match(day) and wanted(day[:4], inst):
                for f in walk_files(os.path.join(sdir, day)):
                    twin = os.path.join(cdir, os.path.relpath(f, sdir))
                    if same_file(f, twin):
                        add(day[:4], inst, Item('screenshot-dup', os.path.relpath(f, SRC), os.path.relpath(twin, SRC)))
                    else:
                        add(day[:4], inst, Item('screenshot-only', os.path.relpath(f, SRC)))
    for inst in listdir(os.path.join(SRC, 'results')):
        for name in listdir(os.path.join(SRC, 'results', inst)):
            m = RESULTS_LOG.match(name)
            if m and wanted(m.group(1)[:4], inst):
                add(m.group(1)[:4], inst, Item('text', os.path.join('results', inst, name)))
    for inst in listdir(os.path.join(SRC, 'logs')):
        p = os.path.join(SRC, 'logs', inst)
        if DAY.match(inst):
            if wanted(inst[:4], VMLOGS):
                for f in walk_files(p):
                    add(inst[:4], VMLOGS, Item('text', os.path.relpath(f, SRC)))
            continue
        for day in listdir(p):
            if DAY.match(day) and wanted(day[:4], inst):
                for f in walk_files(os.path.join(p, day)):
                    add(day[:4], inst, Item('text', os.path.relpath(f, SRC)))
    return plan


def crawler_skipped(rel):
    parts = rel.split('/')
    return '__pycache__' in parts or any(fnmatch.fnmatch(parts[-1], p) for p in CRAWLER_SKIP)


def crawler_items(cur_utc):
    """{yymm: [Item]} of finished crawler output. A site folder belongs to the month it was last
    written in, so a re-crawl moves it to the later month. Paths relative to CRAWLER."""
    plan = {}
    for name in listdir(CRAWLER):
        p = os.path.join(CRAWLER, name)
        if os.path.isdir(p) and re.match(r'^https?_', name):
            files = [f for f in walk_files(p) if not crawler_skipped(os.path.relpath(f, CRAWLER))]
            if files:
                m = utc_month(max(os.path.getmtime(f) for f in files))
                if m < cur_utc:
                    plan.setdefault(m, []).extend(Item('crawler', os.path.relpath(f, CRAWLER)) for f in files)
        elif os.path.isfile(p) and re.match(r'^hyip_evidence_.+\.json$', name):
            m = utc_month(os.path.getmtime(p))
            if m < cur_utc:
                plan.setdefault(m, []).append(Item('crawler', name))
        elif os.path.isdir(p) and name == 'failed_pages':
            for f in walk_files(p):
                rel = os.path.relpath(f, CRAWLER)
                m = utc_month(os.path.getmtime(f))
                if m < cur_utc and not crawler_skipped(rel):
                    plan.setdefault(m, []).append(Item('crawler', rel))
    return plan


def crawler_snapshot_items():
    names = list(CRAWLER_SNAPSHOT)
    names += [n for n in listdir(CRAWLER) if re.match(r'^(urls|crawled_urls)\.txt\..+', n) and not n.endswith('.tmp')]
    return [Item('snapshot', n) for n in names if os.path.isfile(os.path.join(CRAWLER, n))]


def crawler_running():
    """crimson-crawler.service is a oneshot unit: 'activating' while it crawls, 'deactivating'
    while its ExecStopPost steps run. `systemctl is-active` is false in both."""
    r = run(['systemctl', 'show', '-p', 'ActiveState', '--value', 'crimson-crawler.service'])
    return r.stdout.decode().strip() in ('active', 'activating', 'deactivating', 'reloading')


def convert_cost(path):
    """Memory converting this PNG needs, from its header alone; 0 if it is stored as it is."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            mode, (w, h) = im.mode, im.size
    except Exception:
        return 0
    if mode not in ('RGB', 'RGBA') or w > WEBP_MAX or h > WEBP_MAX:
        return 0
    return CONVERT_BASE + w * h * CONVERT_BYTES_PER_PIXEL


def encode_image(path, convert=True):
    """Read one PNG; return the bytes to store (lossless WebP if it decodes to the same pixels,
    else the PNG unchanged), the member suffix, and facts for the manifest."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 300_000_000
    st = os.stat(path)
    data = open(path, 'rb').read()
    res = {'size': len(data), 'mtime': int(st.st_mtime), 'sha256': sha256_bytes(data),
           'data': data, 'suffix': '', 'pixels': '-'}
    if not convert:
        return res                                   # too big to convert within the memory budget
    try:
        im = Image.open(io.BytesIO(data))
        mode, (w, h) = im.mode, im.size
        if mode not in ('RGB', 'RGBA') or w > WEBP_MAX or h > WEBP_MAX:
            return res                               # WebP cannot hold it exactly: keep the PNG
        im.load()
    except Exception:
        return res                                   # not a readable image: stored as it is
    # Pixels are compared by SHA-256, so no step holds two full copies of a page's pixels.
    pixels_sha = sha256_bytes(im.tobytes())
    buf = io.BytesIO()
    im.save(buf, 'WEBP', lossless=True, quality=80, method=4, exact=True)
    im.close()
    del im
    webp = buf.getvalue()
    del buf
    back = Image.open(io.BytesIO(webp))
    back.load()
    if back.mode != mode:
        back = back.convert(mode)
    if back.size != (w, h) or sha256_bytes(back.tobytes()) != pixels_sha:
        return res                                   # never happens for lossless; PNG kept if it did
    res.update(data=webp, suffix='.webp', pixels=f'{mode} {w}x{h} {pixels_sha}')
    return res


def zstd(data):
    r = run(['zstd', '-q', '-10', '-c'], input_bytes=data)
    if r.returncode != 0:
        raise RuntimeError(f'zstd failed: {r.stderr.decode(errors="replace")}')
    return r.stdout


def add_member(tar, name, data, mtime):
    ti = tarfile.TarInfo(name)
    ti.size = len(data)
    ti.mtime = mtime
    ti.mode = 0o644
    tar.addfile(ti, io.BytesIO(data))


def render_manifest(entries):
    lines = ['\t'.join(MANIFEST_FIELDS)]
    for e in entries:
        lines.append('\t'.join(str(e[k]) for k in MANIFEST_FIELDS))
    return ('\n'.join(lines) + '\n').encode()


def parse_manifest(text):
    rows = text.splitlines()
    head = rows[0].split('\t')
    out = []
    for line in rows[1:]:
        if line:
            e = dict(zip(head, line.split('\t')))
            e['size'], e['mtime'] = int(e['size']), int(e['mtime'])
            out.append(e)
    return out


def build(name, items, base, prefix, stage):
    """Write <stage>/<name>.tar and <name>.manifest.tsv; return the manifest entries."""
    os.makedirs(stage, exist_ok=True)
    tmp = os.path.join(stage, f'{name}.tar.part')
    entries = []
    for it in items:
        if '\t' in it.path or '\n' in it.path:
            raise RuntimeError(f'cannot archive a path with a tab or newline: {it.path!r}')
    images = [it for it in items if it.kind in IMAGE_KINDS and it.path.lower().endswith('.png')]
    image_ids = {id(it) for it in images}
    others = [it for it in items if it.kind != 'screenshot-dup' and id(it) not in image_ids]
    dups = [it for it in items if it.kind == 'screenshot-dup']
    t0 = time.time()
    with tarfile.open(tmp, 'w', format=tarfile.PAX_FORMAT) as tar:
        with ProcessPoolExecutor(CONVERTERS) as pool:
            # Conversions start only while the memory they need fits CONVERT_BUDGET; results are
            # written in the images' order.
            running, results, written, too_big = {}, {}, 0, 0

            def collect():
                nonlocal written
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for fut in done:
                    results[running.pop(fut)[0]] = fut.result()
                while written in results:
                    it, res = images[written], results.pop(written)
                    written += 1
                    member = prefix + (it.path[:-4] + '.webp' if res['suffix'] == '.webp' else it.path)
                    add_member(tar, member, res['data'], res['mtime'])
                    entries.append({'kind': it.kind, 'path': it.path, 'size': res['size'], 'mtime': res['mtime'],
                                    'sha256': res['sha256'], 'member': member,
                                    'member_sha256': sha256_bytes(res['data']), 'pixels': res['pixels'], 'twin': '-'})
                    if written % 500 == 0:
                        log(f'    {written}/{len(images)} image(s) converted ({time.time() - t0:.0f} s)')

            for i, it in enumerate(images):
                path = os.path.join(base, it.path)
                cost = convert_cost(path)
                convert = cost <= CONVERT_BUDGET
                if not convert:
                    too_big += 1
                    cost = 0
                while running and (len(running) >= CONVERTERS
                                   or sum(c for _, c in running.values()) + cost > CONVERT_BUDGET):
                    collect()
                running[pool.submit(encode_image, path, convert)] = (i, cost)
            while running:
                collect()
            if too_big:
                log(f'    {too_big} image(s) too big to convert within {CONVERT_BUDGET >> 20} MB: stored as PNG')
        for it in others:
            p = os.path.join(base, it.path)
            st = os.stat(p)
            data = open(p, 'rb').read()
            packed = zstd(data)
            member = prefix + it.path + '.zst'
            add_member(tar, member, packed, int(st.st_mtime))
            entries.append({'kind': it.kind, 'path': it.path, 'size': len(data), 'mtime': int(st.st_mtime),
                            'sha256': sha256_bytes(data), 'member': member, 'member_sha256': sha256_bytes(packed),
                            'pixels': '-', 'twin': '-'})
        for it in dups:
            p = os.path.join(base, it.path)
            st = os.stat(p)
            entries.append({'kind': it.kind, 'path': it.path, 'size': st.st_size, 'mtime': int(st.st_mtime),
                            'sha256': sha256_file(p), 'member': '-', 'member_sha256': '-', 'pixels': '-',
                            'twin': it.twin})
        manifest = render_manifest(entries)
        add_member(tar, 'MANIFEST.tsv', manifest, int(time.time()))
    with open(os.path.join(stage, f'{name}.manifest.tsv'), 'wb') as f:
        f.write(manifest)
    os.replace(tmp, os.path.join(stage, f'{name}.tar'))
    return entries


def delete_local(entries, base, stops):
    removed, changed, dirs = 0, [], set()
    for e in entries:
        if e['kind'] not in DELETABLE:
            continue
        p = os.path.join(base, e['path'])
        try:
            st = os.stat(p)
        except FileNotFoundError:
            continue
        if st.st_size == e['size'] and int(st.st_mtime) == e['mtime']:
            os.remove(p)
            removed += 1
            dirs.add(os.path.dirname(p))
        else:
            changed.append(e['path'])
    def root_of(d):
        """The day or site folder a file was in: the highest folder below a stop."""
        if d in stops or not d.startswith(base + '/'):
            return None
        while os.path.dirname(d) not in stops and os.path.dirname(d).startswith(base + '/'):
            d = os.path.dirname(d)
        return d

    # Empty folders inside those day and site folders go too, including ones that never held a
    # file (recv.py leaves an empty site folder when it deletes a rejected page's screenshot).
    for r in sorted({r for r in map(root_of, dirs) if r}):
        for cur, _, _ in os.walk(r, topdown=False):
            if cur not in stops and os.path.isdir(cur) and not os.listdir(cur):
                os.rmdir(cur)
    for d in sorted(dirs, key=lambda x: -x.count('/')):
        while d not in stops and d.startswith(base + '/') and os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
            d = os.path.dirname(d)
    if changed:
        log(f'    {len(changed)} file(s) changed since packaging and were kept, e.g. {changed[:3]}')
    return removed


def stops_for(base):
    """Folders the empty-folder cleanup never removes."""
    stops = {base}
    if base == SRC:
        for inst in listdir(os.path.join(SRC, 'data')):
            stops |= {os.path.join(SRC, 'data', inst, d) for d in ('check', 'screenshots', 'ocr')}
            stops.add(os.path.join(SRC, 'data', inst))
        for top in ('logs', 'results'):
            stops.add(os.path.join(SRC, top))
            stops |= {os.path.join(SRC, top, inst) for inst in listdir(os.path.join(SRC, top)) if not DAY.match(inst)}
    else:
        stops |= {os.path.join(base, 'failed_pages'), os.path.join(base, 'logs')}
    return stops


def free_bytes(path):
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize


def process(yymm, name, items, base, prefix, dry):
    month = month_name(yymm)
    stage = os.path.join(STAGING, month)
    counts = {}
    for it in items:
        counts[it.kind] = counts.get(it.kind, 0) + 1
    size = sum(os.path.getsize(os.path.join(base, it.path)) for it in items if it.kind != 'screenshot-dup')
    log(f'-- {month} {name}: {len(items)} file(s), {size / 1e9:.2f} GB to store '
        f'({", ".join(f"{k} {v}" for k, v in sorted(counts.items()))})')
    rc, out, err = broker(['status', month, name], timeout=300)
    state = out.strip().splitlines()[-1] if rc == 0 and out.strip() else ''
    if state not in ('none', 'uploaded', 'verified', 'dropped'):
        log(f'    could not read the package state from the broker: {(out + err).strip()[-300:]}')
        return False
    log(f'    broker: {state}')
    if dry:
        return True
    man_path = os.path.join(stage, f'{name}.manifest.tsv')
    tar_path = os.path.join(stage, f'{name}.tar')
    if state == 'dropped':
        log(f'    already archived; these {len(items)} file(s) of that month stay here (check them by hand)')
        return True
    if state == 'verified':
        if not os.path.exists(man_path):
            os.makedirs(stage, exist_ok=True)
            if run(['rsync', '-a', '-e', ' '.join(SSH), f'{REMOTE}:{ARCH}/packages/{month}/{name}.manifest.tsv',
                    man_path], timeout=600).returncode != 0:
                log('    could not fetch the verified manifest; nothing deleted')
                return False
        entries = parse_manifest(open(man_path, encoding='utf-8').read())
    else:
        need = int(size * 0.9) + (512 << 20)
        os.makedirs(STAGING, exist_ok=True)
        if free_bytes(STAGING) < need:
            log(f'    not enough free space here to build it (needs ~{need / 1e9:.1f} GB); nothing deleted')
            return False
        t0 = time.time()
        entries = build(name, items, base, prefix, stage)
        tar_size = os.path.getsize(tar_path)
        log(f'    package {tar_size / 1e9:.2f} GB ({100 * tar_size / max(size, 1):.0f}% of the originals) '
            f'built in {time.time() - t0:.0f} s')
        tar_sha = sha256_file(tar_path)
        if not rsync([tar_path, man_path], f'{ARCH}/packages/{month}/'):
            log('    upload failed; nothing deleted')
            return False
        rc, out, err = broker(['verify', month, name, '--sha256', tar_sha])
        log('    ' + (out + (err if rc else '')).strip().replace('\n', '\n    '))
        if rc != 0:
            log('    the broker did not verify the package; nothing deleted')
            return False
    removed = delete_local(entries, base, stops_for(base))
    log(f'    deleted {removed} file(s) here')
    rc, out, err = broker(['drop', month, name])
    log('    ' + (out + (err if rc else '')).strip().replace('\n', '\n    '))
    if rc != 0:
        log('    the broker could not drop its daily copies (they stay; nothing is lost)')
        return False
    for p in (tar_path, man_path, tar_path + '.part'):
        if os.path.exists(p):
            os.remove(p)
    if os.path.isdir(stage) and not listdir(stage):
        os.rmdir(stage)
    return True


def archive(dry=False, only_month=None, only_name=None):
    # A month is packaged once it ended at least PACKAGE_DAY - 1 days ago (New York dates for the
    # instances' files, UTC for the crawler's): the first run that packages it is the one on the
    # PACKAGE_DAY-th of the next month.
    if not (PACKAGE_DAY.isdigit() and 2 <= int(PACKAGE_DAY) <= 28):
        copy_daily(dry)
        log(f'== CRIMSON_ARCHIVE_PACKAGE_DAY must be a day from 2 to 28, not {PACKAGE_DAY!r}; nothing packaged')
        return False
    delay = datetime.timedelta(days=int(PACKAGE_DAY) - 1)
    cur = (now_ny() - delay).strftime('%y%m')
    cur_utc = (datetime.datetime.now(datetime.timezone.utc) - delay).strftime('%y%m')
    log(f'== monthly packages on {HOST} (package day {PACKAGE_DAY}): months before {month_name(cur)} are due')
    if not copy_daily(dry):
        log('== the daily copy failed, so the broker may lack copies to check against; nothing packaged')
        return False
    plan = []
    for yymm, packages in instance_items(cur, only_month, only_name).items():
        for name, items in packages.items():
            plan.append((yymm, name, items, SRC, ''))
    if os.path.isdir(CRAWLER) and (not only_name or only_name == f'crawler-{HOST}'):
        if crawler_running():
            log('  the crawler is running; its output is packaged on a later run')
        else:
            snap = crawler_snapshot_items()
            for yymm, items in crawler_items(cur_utc).items():
                plan.append((yymm, f'crawler-{HOST}', items + snap, CRAWLER, 'crawler/'))
    plan.sort(key=lambda p: (p[0], p[1].startswith('crawler-'), p[1]))
    if only_month:
        plan = [p for p in plan if month_name(p[0]) == only_month]
    if only_name:
        plan = [p for p in plan if p[1] == only_name]
    if not plan:
        log('== nothing to package')
        return True
    ok = True
    for yymm, name, items, base, prefix in plan:
        if base == CRAWLER and crawler_running():    # a long run can reach this after a pass started
            log(f'-- {month_name(yymm)} {name}: the crawler has started; packaged on a later run')
            continue
        try:
            good = process(yymm, name, items, base, prefix, dry)
        except Exception as e:
            log(f'    error: {e!r}; nothing deleted for this package')
            good = False
        ok &= good
    log(f'== monthly packages {"OK" if ok else "FAILED for at least one package (the next run tries again)"}')
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('job', choices=['copy', 'archive'])
    ap.add_argument('--dry-run', action='store_true', help='show what would be copied or packaged; change nothing')
    ap.add_argument('--month', help='archive: only this finished month (YYYY-MM)')
    ap.add_argument('--only', help=f'archive: only this package: an instance (e.g. 1-2), crawler-{HOST} or {VMLOGS}')
    args = ap.parse_args()
    _lock = lock()
    os.nice(5)
    ok = copy_daily(args.dry_run) if args.job == 'copy' else archive(args.dry_run, args.month, args.only)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
