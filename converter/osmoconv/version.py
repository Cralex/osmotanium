"""Osmotanium's version, shared by the converter and the player build.

VERSION names a release. Between releases it carries "-dev" and names the release being worked
towards; describe() then adds the git commit, so a snapshot says exactly what it was built from.

DATA_VERSION is the format of the files the converter writes. A player reads only its own
format, so a new converter only needs a new player when this number changes. The start of
osmo.dat never changes: magic, data version, then the converter's version as a string, so any
player can say which converter made the data, whatever the format after it.
"""
import os
import subprocess

VERSION = '2.0.0-rc.1'
DATA_VERSION = 17


def describe():
    """VERSION, plus '+<commit>' for a -dev version run from a git checkout."""
    if not VERSION.endswith('-dev'):
        return VERSION
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        commit = subprocess.run(['git', '-C', here, 'rev-parse', '--short', 'HEAD'],
                                capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:     # no git, or no processes at all (a browser)
        commit = ''
    return f'{VERSION}+{commit}' if commit else VERSION
