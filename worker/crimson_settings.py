"""Crimson's settings: every address and secret comes from the VM's settings file, never the code.

The settings file, /home/ubuntu/.crimson_env.systemd, holds KEY=VALUE lines (deploy/crimson.env.example
lists them). systemd loads it into every Crimson service (EnvironmentFile=). A script started by hand
from a shell does not get that environment, so setting() falls back to reading the file itself:

    from crimson_settings import setting
    QUEUE_IP = setting('BROKER_IP', required=True)

The environment comes first, then the file; CRIMSON_ENV_FILE names another file. The file is parsed
the way systemd parses the simple cases Crimson uses: blank lines and lines starting with # or ; are
skipped, and one pair of matching quotes around a value is removed. deploy/envfile.py, which the
install scripts run, uses the same parser.

Installed next to recv.py (/home/ubuntu/crimson/src); the crawler's scripts in
src/authentication_crawling import it from the folder above their own.
"""
import os
import sys

ENV_FILE = os.environ.get('CRIMSON_ENV_FILE', '/home/ubuntu/.crimson_env.systemd')
_from_file = None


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


def setting(key, default='', required=False):
    """KEY's value from the environment, else from the settings file, else default.

    required=True stops the script with a message naming the key and the file when it has no value.
    """
    global _from_file
    value = os.environ.get(key)
    if not value:
        if _from_file is None:
            try:
                _from_file = read_env(ENV_FILE)
            except OSError:
                _from_file = {}
        value = _from_file.get(key)
    if value:
        return value
    if required:
        sys.exit(f'{key} is not set: add it to {ENV_FILE} (deploy/crimson.env.example describes it)')
    return default
