#!/usr/bin/env python3
"""Crimson funnel report: how many domains each stage passed or dropped, and why.

Run it on any Crimson VM, as ubuntu:

    python3 /home/ubuntu/crimson/src/funnel_report.py            # today (New York date)
    python3 /home/ubuntu/crimson/src/funnel_report.py 261201     # a given log day (YYMMDD)

On the broker it reads the filters' logs; on a worker, every recv.py instance's logs. It only
reads files. The drop reasons come from the logging added on December 1, 2026; for earlier
days those lines have no reason and are counted as "not recorded".

The queue cap's drops are not in any log: compare the broker's "sent to incubation" a day
earlier with the sum of "domains taken" on the three workers (see the guide, Investigating
the pipeline).
"""
import collections
import glob
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

SRC = '/home/ubuntu/crimson/src'


def ny_date():
    # New York date without pytz: UTC-5, or UTC-4 from the second Sunday of March to the
    # first Sunday of November (the log folders follow America/New_York).
    now = datetime.now(timezone.utc)
    y = now.year
    start = datetime(y, 3, 8, 7, tzinfo=timezone.utc) + timedelta(days=(6 - datetime(y, 3, 8).weekday()) % 7)
    end = datetime(y, 11, 1, 6, tzinfo=timezone.utc) + timedelta(days=(6 - datetime(y, 11, 1).weekday()) % 7)
    return (now - timedelta(hours=4 if start <= now < end else 5)).strftime('%y%m%d')


def lines(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                yield line.rstrip('\n')
    except FileNotFoundError:
        return


def count_lines(path):
    try:
        with open(path, 'rb') as f:
            return sum(chunk.count(b'\n') for chunk in iter(lambda: f.read(1 << 20), b''))
    except FileNotFoundError:
        return 0


def message(line):
    """recv.py's log() writes '<time>\\t<SCREENNO>:\\t<message>'."""
    parts = line.split('\t', 2)
    return parts[2] if len(parts) == 3 else line


def top(counter, n=8, indent='      '):
    total = sum(counter.values())
    for k, v in counter.most_common(n):
        print(f'{indent}{v:>9,}  {v / total:6.1%}  {k}')
    rest = total - sum(v for _, v in counter.most_common(n))
    if rest:
        print(f'{indent}{rest:>9,}          (other)')


def broker(day):
    d = os.path.join(SRC, 'logs', day)
    if not os.path.isdir(d):
        sys.exit(f'No broker logs for {day} (no folder {d})')
    print(f'Broker, log day {day}')
    sums, times = collections.Counter(), []
    for line in lines(os.path.join(d, 'filter_counts.txt')):
        times.append(line.split(' ', 1)[0])
        for k, v in re.findall(r'(\w+)=(\d+)', line):
            if k not in ('pid', 'seconds'):
                sums[k] += int(v)
    if sums:
        # filter_counts.txt covers only the time the filters ran since their counts began (each line
        # is a filter's counts for the 10 minutes before it), so these do not match the whole-day
        # lists below after a filter restart.
        print(f'  From filter_counts.txt, lines written {times[0]} to {times[-1]} (New York time):')
        print(f"    certificates read by the filters   {sums['certs']:>12,}")
        print(f"    host names checked                 {sums['names']:>12,}")
        print(f"    failed the keyword filter          {sums['names'] - sums['passed']:>12,}"
              f"  (sample: logs/{day}/failed_url_filter_sample.txt)")
        print(f"    passed / duplicates / sent         {sums['passed']:,} / {sums['deduped']:,} / {sums['sent']:,}")
    else:
        print('  (no filter_counts.txt yet: each filter writes a line 10 minutes after it starts and every '
              '10 minutes after that; the counts began on December 1, 2026)')
    passed = count_lines(os.path.join(d, 'passed_url_filter.txt'))
    deduped = count_lines(os.path.join(d, 'deduped.txt'))
    sent = count_lines(os.path.join(d, 'sent.txt'))
    print('  Whole day, from the name lists:')
    print(f'    passed the keyword filter          {passed:>12,}')
    print(f'    dropped as recent duplicates       {deduped:>12,}')
    print(f'    sent to incubation_queue           {sent:>12,}')
    try:
        out = subprocess.run(['sudo', '-n', 'rabbitmqctl', 'list_queues', '-q', 'name', 'messages_ready', 'consumers'],
                             capture_output=True, text=True, timeout=60).stdout
        print('  queues now (name, ready, consumers):')
        for row in out.strip().splitlines():
            print('    ' + row)
    except Exception as e:
        print(f'  (queues not read: {e})')


def worker(day):
    for inst_dir in sorted(glob.glob(os.path.join(SRC, 'logs', '*', day))):
        inst = inst_dir.split(os.sep)[-2]
        outcomes = collections.Counter()
        taken = repeats = 0
        for line in lines(os.path.join(inst_dir, 'worker.txt')):
            m = message(line)
            if 'Received' in m:
                taken += 1
            elif m.strip().startswith('[x] Dup '):
                repeats += 1   # taken again within the instance's last 1,000 names: skipped
            mm = re.match(r'\[x\] Done \S+ (.*)$', m.strip())
            if mm:
                outcomes[mm.group(1)] += 1
        if not taken and not outcomes:
            continue
        print(f'Worker instance {inst}, log day {day}')
        finished = sum(outcomes.values())
        print(f'  domains taken from cryptoscams     {taken:>10,}   (finished: {finished:,}; skipped as repeats: '
              f'{repeats:,}; in progress: {max(0, taken - finished - repeats):,})')
        top(outcomes, 12, '    ')

        unavailable = collections.Counter()
        for line in lines(os.path.join(inst_dir, 'unavailable.txt')):
            fields = message(line).split('\t')
            unavailable[fields[1] if len(fields) > 1 else 'http 4xx/5xx (code not recorded)'] += 1
        logged = sum(unavailable.values())
        unreachable = outcomes.get('unreachable.', 0)
        if unreachable > logged:
            unavailable['not recorded (before Dec 1, 2026)'] += unreachable - logged
        if unavailable:
            print('  unreachable, by reason (unavailable.txt):')
            top(unavailable)

        for name, label in (('html_filter_reasons.txt', 'rejected by the HTML content filter, by reason'),
                            ('ocr_filter_reasons.txt', 'rejected by the filter after OCR, by reason')):
            reasons = collections.Counter(message(l).split('\t')[-1] for l in lines(os.path.join(inst_dir, name)))
            if reasons:
                print(f'  {label} ({name}):')
                top(reasons)

        shots = collections.Counter()
        for line in lines(os.path.join(inst_dir, 'errors.txt')):
            m = message(line)
            if ',screenshot,' in m:
                shots[m.split(',screenshot,', 1)[1].split(':')[0]] += 1
        if shots:
            print('  screenshot failures, by error (errors.txt):')
            top(shots)

        verdicts = collections.Counter()
        for line in lines(os.path.join(inst_dir, 'ollama_verdicts.txt')):
            f = message(line).split(',')
            if len(f) >= 4:
                verdicts[f[2]] += 1
        esc = count_lines(os.path.join(inst_dir, 'ollama_escalations.txt'))
        print(f'  local verdicts: {dict(verdicts)}; sent to OpenAI: {esc:,}; '
              f'confirmed: {count_lines(os.path.join(inst_dir, "llm_scams.txt")):,}; '
              f'needs retry: {count_lines(os.path.join(inst_dir, "needs_retry.txt")):,}')
        print()


if __name__ == '__main__':
    day = sys.argv[1] if len(sys.argv) > 1 else ny_date()
    if not re.fullmatch(r'\d{6}', day):
        sys.exit(__doc__)
    if os.path.exists(os.path.join(SRC, 'send.py')) and not os.path.exists(os.path.join(SRC, 'recv.py')):
        broker(day)
    elif glob.glob(os.path.join(SRC, 'logs', '*', day, 'worker.txt')):
        worker(day)
    else:
        sys.exit(f'No Crimson logs for {day} under {SRC}/logs')
