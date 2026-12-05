#!/usr/bin/env python3
"""Read one value from Crimson's settings file, for the install scripts and shell commands.

The settings file is ~/.crimson_env.systemd: KEY=VALUE lines that systemd loads into every Crimson
service (EnvironmentFile=), and that Crimson's scripts read through worker/crimson_settings.py when
started by hand. This uses the same parser.

    envfile.py get FILE KEY        print KEY's value (empty if unset)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'worker'))
from crimson_settings import read_env  # noqa: E402


def main(argv):
    if len(argv) == 3 and argv[0] == 'get':
        print(read_env(argv[1]).get(argv[2], ''))
        return 0
    sys.exit(__doc__)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
