#!/usr/bin/env python3
"""Read Crimson's settings file and fill the repository's placeholders from it.

The settings file is ~/.crimson_env.systemd: KEY=VALUE lines that systemd loads into every Crimson
service (EnvironmentFile=). This parses it the way systemd does for the simple cases Crimson uses:
blank lines and lines starting with # or ; are skipped, and one pair of matching quotes around a
value is removed.

    envfile.py get  FILE KEY                     print KEY's value (empty if unset)
    envfile.py fill FILE TARGET PLACEHOLDER=KEY ...
                                                 replace each PLACEHOLDER in TARGET with KEY's value

fill refuses values that would break the Python string literal the placeholder sits in (quotes,
backslashes, newlines), and fails if a placeholder is missing from TARGET, so a renamed placeholder
cannot be skipped silently. A KEY with no value leaves its placeholder in place and is reported.
"""
import sys


def read_env(path):
    values = {}
    with open(path, encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line[0] in '#;' or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
                value = value[1:-1]
            values[key] = value
    return values


def main(argv):
    if len(argv) >= 3 and argv[0] == 'get':
        print(read_env(argv[1]).get(argv[2], ''))
        return 0
    if len(argv) >= 4 and argv[0] == 'fill':
        env, target = read_env(argv[1]), argv[2]
        with open(target, encoding='utf-8') as f:
            text = f.read()
        unfilled = []
        for pair in argv[3:]:
            placeholder, key = pair.split('=', 1)
            if placeholder not in text:
                sys.exit(f'{target}: placeholder {placeholder} not found')
            value = env.get(key, '')
            if not value:
                unfilled.append(f'{placeholder} ({key} is empty)')
                continue
            if any(c in value for c in '"\'\\\n'):
                sys.exit(f'{key}: quotes, backslashes and newlines are not allowed in this value')
            text = text.replace(placeholder, value)
        with open(target, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        for item in unfilled:
            print(f'WARNING: {target}: left {item}', file=sys.stderr)
        return 0
    sys.exit(__doc__)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
