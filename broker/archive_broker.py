#!/usr/bin/env python3
"""Crimson's archive tools on the broker VM (VM4). See docs/project-overview.md, "The archive".

The archive is the broker's 200 GB disk (CRIMSON_ARCHIVE_DIR, default
/home/ubuntu/storage/crimson-archive). Workers keep daily copies there and, once a month, upload
one package per instance and one per crawler (crimson_archive.py on the workers). This script
checks those packages and packages this VM's own logs:

  status YYYY-MM NAME      print none, uploaded, verified or dropped
  verify YYYY-MM NAME [--sha256 X]
                           check a package before anything is deleted: the upload is intact; every
                           original in the manifest matches its daily copy here byte for byte;
                           every compressed text decompresses to the original; every WebP decodes
                           to the original's pixels; and a sample of the daily PNGs decodes to the
                           same pixels. Writes NAME.verified.
  drop YYYY-MM NAME        delete the daily copies a verified package replaces (the worker runs it
                           after deleting its own copy of the month). Writes NAME.dropped.
  broker-logs [--dry-run]  package every finished month of this VM's own logs (the filters'
                           src/logs/<day>/ and the listener's rotated src/sender-logs/*.log.<date>)
                           into packages/YYYY-MM/broker-logs.tar, check it, then delete them here
  list                     every package and its state
"""
import argparse
import collections
import datetime
import fcntl
import hashlib
import io
import json
import os
import random
import re
import subprocess
import sys
import tarfile
import time
from zoneinfo import ZoneInfo

ARCH_DEFAULT = os.environ.get('CRIMSON_ARCHIVE_DIR', '/home/ubuntu/storage/crimson-archive')
# The archive disk's mount point. Nothing runs if it is not mounted. Empty: no check.
MOUNT = os.environ.get('CRIMSON_ARCHIVE_MOUNT', '/home/ubuntu/storage')
SRC_DIR = '/home/ubuntu/crimson/src'
LOGS = os.path.join(SRC_DIR, 'logs')                 # the filters' (send.py) day folders
SENDER_LOGS = os.path.join(SRC_DIR, 'sender-logs')   # the listener's log, rotated daily
ROTATED = re.compile(r'^.+\.log\.20(\d{2})-(\d{2})-\d{2}$')
LOCK = os.path.join(SRC_DIR, '.archive_broker.lock')
NY = ZoneInfo('America/New_York')
DAY = re.compile(r'^\d{6}$')
MONTH = re.compile(r'^\d{4}-\d{2}$')
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
SPOT_CHECK = 20
MANIFEST_FIELDS = ['kind', 'path', 'size', 'mtime', 'sha256', 'member', 'member_sha256', 'pixels', 'twin']


def say(msg):
    print(msg, flush=True)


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
    except FileNotFoundError:
        return []


def walk_files(top):
    out = []
    for root, dirs, files in os.walk(top):
        dirs.sort()
        out += [os.path.join(root, n) for n in sorted(files)]
    return out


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


def render_manifest(entries):
    lines = ['\t'.join(MANIFEST_FIELDS)] + ['\t'.join(str(e[k]) for k in MANIFEST_FIELDS) for e in entries]
    return ('\n'.join(lines) + '\n').encode()


def zstd(data, decompress=False):
    r = subprocess.run(['zstd', '-q', '-d', '-c'] if decompress else ['zstd', '-q', '-10', '-c'],
                       input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f'zstd failed: {r.stderr.decode(errors="replace")}')
    return r.stdout


def pixel_hash(data, mode):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 300_000_000
    im = Image.open(io.BytesIO(data))
    im.load()
    if im.mode != mode:
        im = im.convert(mode)
    return f'{mode} {im.size[0]}x{im.size[1]} {sha256_bytes(im.tobytes())}'


def take_lock():
    """One verify, drop or broker-logs run at a time: this VM has 2 CPUs, and three workers may
    ask at once. The others wait their turn."""
    fd = open(LOCK, 'w')
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def require_mount():
    if MOUNT and not os.path.ismount(MOUNT):
        say(f'FAIL: the archive disk is not mounted at {MOUNT}; nothing done')
        sys.exit(2)


def check_args(month, name):
    if not MONTH.match(month) or not NAME.match(name):
        say(f'FAIL: bad month or package name: {month!r} {name!r}')
        sys.exit(2)


def paths(arch, month, name):
    d = os.path.join(arch, 'packages', month)
    return {'dir': d, 'tar': os.path.join(d, f'{name}.tar'), 'manifest': os.path.join(d, f'{name}.manifest.tsv'),
            'verified': os.path.join(d, f'{name}.verified'), 'dropped': os.path.join(d, f'{name}.dropped')}


def state(arch, month, name):
    p = paths(arch, month, name)
    for s in ('dropped', 'verified'):
        if os.path.exists(p[s]):
            return s
    return 'uploaded' if os.path.exists(p['tar']) else 'none'


def daily_path(arch, name, e):
    """Where the daily copy of a manifest entry lives in the archive."""
    if name.startswith('crawler-'):
        return os.path.join(arch, 'crawler', name[len('crawler-'):], e['path'])
    if name.startswith('vmlogs-'):              # logs/<day>/<file> -> logs/vmlogs-<host>/<day>/<file>
        return os.path.join(arch, 'logs', name, e['path'][len('logs/'):])
    parts = e['path'].split('/')
    if e['kind'] == 'screenshot-only':          # data/<inst>/screenshots/<day>/... -> screenshots-only
        parts[2] = 'screenshots-only'
    return os.path.join(arch, *parts)


def month_daily_files(arch, name, month):
    """The daily copies here of one instance's month, or of one VM's logs outside any instance."""
    yymm = month[2:4] + month[5:7]
    vmlogs = name.startswith('vmlogs-')
    tops = [('logs', name)] if vmlogs else [('data', name, 'check'), ('data', name, 'screenshots-only'), ('logs', name)]
    out = []
    for sub in tops:
        top = os.path.join(arch, *sub)
        for d in listdir(top):
            if DAY.match(d) and d.startswith(yymm):
                out += walk_files(os.path.join(top, d))
    if not vmlogs:
        rdir = os.path.join(arch, 'results', name)
        out += [os.path.join(rdir, n) for n in listdir(rdir) if n.startswith(f'results.log.{yymm}')]
    return out


def prune(dirs, stops):
    for d in sorted(set(dirs), key=lambda x: -x.count('/')):
        while d not in stops and os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
            d = os.path.dirname(d)


def write_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def check_members(tar_path, entries, manifest_bytes, errors, counts):
    """Every member intact and lossless against the manifest; the manifest inside matches."""
    by_member = {e['member']: e for e in entries if e['member'] != '-'}
    seen, inside = set(), None
    with tarfile.open(tar_path) as tar:
        for m in tar:
            if not m.isfile():
                continue
            data = tar.extractfile(m).read()
            if m.name == 'MANIFEST.tsv':
                inside = data
                continue
            e = by_member.get(m.name)
            if e is None:
                errors.append(f'{m.name}: in the package but not in the manifest')
                continue
            seen.add(m.name)
            if sha256_bytes(data) != e['member_sha256']:
                errors.append(f'{m.name}: damaged (its SHA-256 differs from the manifest)')
            elif m.name.endswith('.zst'):
                raw = zstd(data, decompress=True)
                if len(raw) != e['size'] or sha256_bytes(raw) != e['sha256']:
                    errors.append(f'{m.name}: does not decompress to the original')
                else:
                    counts['text decompressed to the original'] += 1
            elif m.name.endswith('.webp'):
                if pixel_hash(data, e['pixels'].split(' ')[0]) != e['pixels']:
                    errors.append(f'{m.name}: does not decode to the original pixels')
                else:
                    counts['WebP decoded to the original pixels'] += 1
            elif sha256_bytes(data) != e['sha256']:
                errors.append(f'{m.name}: stored file differs from the original')
            else:
                counts['stored unchanged'] += 1
    for name in sorted(set(by_member) - seen):
        errors.append(f'{name}: in the manifest but missing from the package')
    if inside != manifest_bytes:
        errors.append('the manifest inside the package differs from the uploaded manifest')


def verify(arch, month, name, sha):
    check_args(month, name)
    require_mount()
    p = paths(arch, month, name)
    if os.path.exists(p['verified']):
        say(f'{month} {name}: verified (already)')
        return 0
    if not (os.path.exists(p['tar']) and os.path.exists(p['manifest'])):
        say(f'FAIL: {month} {name}: package or manifest missing in {p["dir"]}')
        return 1
    t0 = time.time()
    tar_sha = sha256_file(p['tar'])
    if sha and tar_sha != sha:
        say(f'FAIL: {month} {name}: the package here differs from the one the worker built')
        return 1
    manifest_bytes = open(p['manifest'], 'rb').read()
    entries = parse_manifest(manifest_bytes.decode())
    by_path = {e['path']: e for e in entries}
    errors, notes, counts = [], [], collections.Counter()
    check_members(p['tar'], entries, manifest_bytes, errors, counts)
    for e in entries:
        if e['kind'] == 'snapshot':
            continue
        if e['kind'] == 'screenshot-dup':
            t = by_path.get(e['twin'])
            if not t or t['sha256'] != e['sha256']:
                errors.append(f'{e["path"]}: listed as a duplicate of {e["twin"]}, which the package does not hold')
            continue
        dp = daily_path(arch, name, e)
        try:
            st = os.stat(dp)
        except FileNotFoundError:
            errors.append(f'{e["path"]}: no daily copy here ({dp})')
            continue
        if st.st_size != e['size'] or sha256_file(dp) != e['sha256']:
            errors.append(f'{e["path"]}: the daily copy here differs from the original')
        else:
            counts['daily copy identical to the original'] += 1
    webps = [e for e in entries if e['member'].endswith('.webp') and e['kind'] != 'snapshot']
    for e in random.sample(webps, min(SPOT_CHECK, len(webps))):
        dp = daily_path(arch, name, e)
        if os.path.exists(dp):
            if pixel_hash(open(dp, 'rb').read(), e['pixels'].split(' ')[0]) != e['pixels']:
                errors.append(f'{e["path"]}: the daily PNG here does not decode to the manifest pixels')
            else:
                counts['daily PNG decoded to the same pixels (sample)'] += 1
    if not name.startswith('crawler-'):
        listed = {daily_path(arch, name, e) for e in entries if e['kind'] not in ('snapshot', 'screenshot-dup')}
        extra = [f for f in month_daily_files(arch, name, month) if f not in listed]
        if extra:
            notes.append(f'{len(extra)} daily cop(ies) of {month} here are not in the package and stay, '
                         f'e.g. {[os.path.relpath(f, arch) for f in extra[:3]]}')
    if errors:
        say(f'FAIL: {month} {name}: {len(errors)} problem(s); nothing verified')
        for line in errors[:40]:
            say(f'  {line}')
        return 1
    write_json(p['verified'], {'verified_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                               'package_sha256': tar_sha, 'entries': len(entries), 'checks': dict(counts),
                               'notes': notes})
    say(f'{month} {name}: VERIFIED in {time.time() - t0:.0f} s; {len(entries)} file(s): '
        + '; '.join(f'{v} {k}' for k, v in counts.items()))
    for n in notes:
        say(f'  note: {n}')
    return 0


def drop(arch, month, name):
    check_args(month, name)
    require_mount()
    p = paths(arch, month, name)
    if os.path.exists(p['dropped']):
        say(f'{month} {name}: dropped (already)')
        return 0
    if not os.path.exists(p['verified']):
        say(f'FAIL: {month} {name}: not verified; no daily copy dropped')
        return 1
    entries = parse_manifest(open(p['manifest'], encoding='utf-8').read())
    removed, kept, dirs = 0, [], []
    for e in entries:
        if e['kind'] in ('snapshot', 'screenshot-dup'):
            continue
        dp = daily_path(arch, name, e)
        try:
            st = os.stat(dp)
        except FileNotFoundError:
            continue
        if st.st_size == e['size'] and (int(st.st_mtime) == e['mtime'] or sha256_file(dp) == e['sha256']):
            os.remove(dp)
            removed += 1
            dirs.append(os.path.dirname(dp))
        else:
            kept.append(os.path.relpath(dp, arch))
    stops = {arch} | {os.path.join(arch, t) for t in ('data', 'logs', 'results', 'crawler')}
    for t in ('data', 'logs', 'results', 'crawler'):
        for s in listdir(os.path.join(arch, t)):
            stops.add(os.path.join(arch, t, s))
            if t == 'data':
                stops |= {os.path.join(arch, t, s, 'check'), os.path.join(arch, t, s, 'screenshots-only')}
            if t == 'crawler':
                stops |= {os.path.join(arch, t, s, 'failed_pages'), os.path.join(arch, t, s, 'logs')}
    prune(dirs, stops)
    # A daily copy that changed after the check is newer data than the package holds: it stays
    # beside the package and is reported, and the drop still finishes.
    write_json(p['dropped'], {'dropped_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                              'daily_copies_removed': removed, 'changed_since_check_and_kept': kept})
    say(f'{month} {name}: dropped {removed} daily cop(ies); the package is now the archive\'s copy')
    if kept:
        say(f'  note: {len(kept)} daily cop(ies) changed since the check and were kept beside the package, '
            f'e.g. {kept[:3]}')
    return 0


def broker_log_files(cur):
    """{yymm: [path relative to SRC_DIR]} of this VM's logs of finished months: the filters' day
    folders logs/<YYMMDD>/ and the listener's rotated sender-logs/<name>.log.<YYYY-MM-DD>."""
    out = {}
    for d in listdir(LOGS):
        if DAY.match(d) and d[:4] < cur:
            out.setdefault(d[:4], []).extend(os.path.relpath(f, SRC_DIR) for f in walk_files(os.path.join(LOGS, d)))
    for n in listdir(SENDER_LOGS):
        m = ROTATED.match(n)
        if m and m.group(1) + m.group(2) < cur and os.path.isfile(os.path.join(SENDER_LOGS, n)):
            out.setdefault(m.group(1) + m.group(2), []).append(os.path.relpath(os.path.join(SENDER_LOGS, n), SRC_DIR))
    return out


def broker_logs(arch, dry):
    require_mount()
    # A month is finished once it ended more than a day ago, so the first run that packages it
    # is the one on the 2nd.
    cur = (datetime.datetime.now(NY) - datetime.timedelta(days=1)).strftime('%y%m')
    ok = True
    for yymm, rels in sorted(broker_log_files(cur).items()):
        month, name = f'20{yymm[:2]}-{yymm[2:]}', 'broker-logs'
        p = paths(arch, month, name)
        files = [os.path.join(SRC_DIR, r) for r in rels]
        size = sum(os.path.getsize(f) for f in files)
        say(f'-- {month} broker logs: {len(files)} file(s), {size / 1e9:.2f} GB; state {state(arch, month, name)}')
        if dry:
            continue
        if os.path.exists(p['dropped']):
            say('   already archived; files of that month found here since are left in place')
            continue
        if not os.path.exists(p['verified']):
            os.makedirs(p['dir'], exist_ok=True)
            tmp = p['tar'] + '.part'
            entries, t0 = [], time.time()
            with tarfile.open(tmp, 'w', format=tarfile.PAX_FORMAT) as tar:
                for f in files:
                    st = os.stat(f)
                    data = open(f, 'rb').read()
                    packed = zstd(data)
                    rel = os.path.relpath(f, SRC_DIR)
                    member = f'broker/{rel}.zst'
                    ti = tarfile.TarInfo(member)
                    ti.size, ti.mtime, ti.mode = len(packed), int(st.st_mtime), 0o644
                    tar.addfile(ti, io.BytesIO(packed))
                    entries.append({'kind': 'broker-log', 'path': rel, 'size': len(data), 'mtime': int(st.st_mtime),
                                    'sha256': sha256_bytes(data), 'member': member,
                                    'member_sha256': sha256_bytes(packed), 'pixels': '-', 'twin': '-'})
                manifest = render_manifest(entries)
                ti = tarfile.TarInfo('MANIFEST.tsv')
                ti.size, ti.mtime, ti.mode = len(manifest), int(time.time()), 0o644
                tar.addfile(ti, io.BytesIO(manifest))
            with open(p['manifest'], 'wb') as f:
                f.write(manifest)
            os.replace(tmp, p['tar'])
            errors, counts = [], collections.Counter()
            check_members(p['tar'], entries, manifest, errors, counts)
            for e in entries:
                st = os.stat(os.path.join(SRC_DIR, e['path']))
                if st.st_size != e['size'] or int(st.st_mtime) != e['mtime']:
                    errors.append(f'{e["path"]}: changed while it was being packaged')
            if errors:
                say(f'   FAIL: {len(errors)} problem(s); nothing deleted')
                for line in errors[:20]:
                    say(f'     {line}')
                ok = False
                continue
            write_json(p['verified'], {'verified_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                                       'package_sha256': sha256_file(p['tar']), 'entries': len(entries),
                                       'checks': dict(counts)})
            say(f'   package {os.path.getsize(p["tar"]) / 1e9:.2f} GB ({100 * os.path.getsize(p["tar"]) / max(size, 1):.0f}%), '
                f'verified in {time.time() - t0:.0f} s: {dict(counts)}')
        entries = parse_manifest(open(p['manifest'], encoding='utf-8').read())
        removed, kept, dirs = 0, [], []
        for e in entries:
            f = os.path.join(SRC_DIR, e['path'])
            try:
                st = os.stat(f)
            except FileNotFoundError:
                continue
            if st.st_size == e['size'] and int(st.st_mtime) == e['mtime']:
                os.remove(f)
                removed += 1
                dirs.append(os.path.dirname(f))
            else:
                kept.append(e['path'])
        prune(dirs, {LOGS, SENDER_LOGS})
        if kept:
            say(f'   {len(kept)} file(s) changed since the check and were kept, e.g. {kept[:3]}')
            ok = False
            continue
        write_json(p['dropped'], {'dropped_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                                  'originals_removed': removed})
        say(f'   deleted {removed} original(s) from {SRC_DIR}')
    return 0 if ok else 1


def list_packages(arch):
    top = os.path.join(arch, 'packages')
    for month in listdir(top):
        for f in listdir(os.path.join(top, month)):
            if f.endswith('.tar'):
                name = f[:-4]
                say(f'{month}  {name:28s} {os.path.getsize(os.path.join(top, month, f)) / 1e9:7.2f} GB  '
                    f'{state(arch, month, name)}')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--archive', default=ARCH_DEFAULT, help='the archive folder (default %(default)s)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for c in ('status', 'verify', 'drop'):
        s = sub.add_parser(c)
        s.add_argument('month')
        s.add_argument('name')
        if c == 'verify':
            s.add_argument('--sha256', help="the package's SHA-256 as the worker computed it")
    s = sub.add_parser('broker-logs')
    s.add_argument('--dry-run', action='store_true')
    sub.add_parser('list')
    a = ap.parse_args()
    arch = a.archive.rstrip('/')
    os.nice(10)
    if a.cmd == 'status':
        check_args(a.month, a.name)
        require_mount()
        say(state(arch, a.month, a.name))
        return 0
    if a.cmd == 'list':
        return list_packages(arch)
    _lock = take_lock()
    if a.cmd == 'verify':
        return verify(arch, a.month, a.name, a.sha256)
    if a.cmd == 'drop':
        return drop(arch, a.month, a.name)
    return broker_logs(arch, a.dry_run)


if __name__ == '__main__':
    sys.exit(main())
