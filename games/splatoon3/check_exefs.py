#!/usr/bin/env python3
"""Check the exact observed base and update NSOs; this does not build the game."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

MANIFEST = Path(__file__).resolve().parent / 'assets/expected-exefs-v2686976.json'
ROLES = ('base', 'update')
MODULES = ('main', 'sdk', 'rtld')


def load_manifest(path=MANIFEST):
    with path.open(encoding='utf-8') as stream:
        pins = json.load(stream)
    if not isinstance(pins, dict) or pins.get('update_cnmt_version_raw') != 2686976:
        raise ValueError('invalid ExeFS manifest version')
    for role in ROLES:
        group = pins.get(role)
        if not isinstance(group, dict) or set(group) != set(MODULES):
            raise ValueError(f'invalid {role} module list in ExeFS manifest')
        for name in MODULES:
            pin = group[name]
            if (not isinstance(pin, dict) or set(pin) != {'size', 'sha256', 'build_id'}
                    or type(pin['size']) is not int or pin['size'] < 0x60
                    or not isinstance(pin['sha256'], str)
                    or not re.fullmatch(r'[0-9a-f]{64}', pin['sha256'])
                    or not isinstance(pin['build_id'], str)
                    or not re.fullmatch(r'[0-9a-f]{64}', pin['build_id'])):
                raise ValueError(f'invalid {role}/{name} entry in ExeFS manifest')
    return pins


def check_module(path, pin, label):
    """Hash the entire opened file and compare its NSO header and identity."""
    with path.open('rb') as source:
        before = os.fstat(source.fileno())
        if before.st_size != pin['size']:
            raise ValueError(f'{label}: size mismatch')
        header = source.read(0x60)
        if len(header) != 0x60 or header[:4] != b'NSO0':
            raise ValueError(f'{label}: invalid NSO header')
        if header[0x40:0x60].hex() != pin['build_id']:
            raise ValueError(f'{label}: build ID mismatch')
        digest = hashlib.sha256(header)
        while block := source.read(1024 * 1024):
            digest.update(block)
        after = os.fstat(source.fileno())
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise ValueError(f'{label}: file changed during verification')
        if digest.hexdigest() != pin['sha256']:
            raise ValueError(f'{label}: SHA-256 mismatch')


def check_exefs(base, update, pins):
    for role, folder in (('base', base), ('update', update)):
        for name in MODULES:
            check_module(folder / name, pins[role][name], f'{role}/{name}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-exefs', required=True, type=Path)
    parser.add_argument('--update-exefs', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        check_exefs(args.base_exefs, args.update_exefs, load_manifest())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f'ExeFS check failed: {error}', file=sys.stderr)
        return 1
    print('Observed ExeFS modules match the recorded manifest; other game content was not checked.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
