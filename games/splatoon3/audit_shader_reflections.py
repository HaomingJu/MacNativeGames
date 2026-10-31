#!/usr/bin/env python3
"""Count fixed note categories in private shader reflections without disclosing them."""

import argparse
import json
from pathlib import Path
import re
import sys

KEY = re.compile(r'[0-9a-f]{16}\Z')


def audit(directory):
    """Return aggregate data only; malformed or inconsistent inputs fail closed.

    This checks the build record against the reflection files, not the library,
    the stamp, actual runtime bindings, or whether defaults are correct.
    """
    with (directory / '_b_build.json').open(encoding='utf-8') as source:
        records = json.load(source)
    if not isinstance(records, list) or not records:
        raise ValueError('invalid build record')
    keys = set()
    for row in records:
        if not isinstance(row, dict) or not isinstance(row.get('key'), str):
            raise ValueError('invalid build record')
        key = row['key']
        if not KEY.fullmatch(key) or key in keys or row.get('st') != 'ok' or row.get('err') != '':
            raise ValueError('invalid build record')
        keys.add(key)
    files = {p.name[:-7] for p in directory.iterdir() if re.fullmatch(r'[0-9a-f]{16}_b\.json', p.name)}
    if files != keys:
        raise ValueError('reflection set does not match build record')
    counts = {'successful_shader_records': len(keys), 'no_facts_shader_records': 0,
              'texture_type_default_notes': 0, 'image_format_default_notes': 0,
              'c1_out_of_bounds_notes': 0, 'translator_notes': 0,
              'other_notes': 0}
    for key in keys:
        with (directory / (key + '_b.json')).open(encoding='utf-8') as source:
            reflection = json.load(source)
        if not isinstance(reflection, dict) or reflection.get('dm_ctl') != key:
            raise ValueError('invalid reflection record')
        notes = reflection.get('notes')
        if not isinstance(notes, list) or any(not isinstance(note, str) for note in notes):
            raise ValueError('invalid reflection notes')
        if notes.count('not in the answer table, queries use defaults') > 1:
            raise ValueError('duplicate no-facts note')
        for note in notes:
            if note == 'not in the answer table, queries use defaults':
                counts['no_facts_shader_records'] += 1
            elif note.startswith('texture handle ') and note.endswith('has no type in the answer table, using 2D'):
                counts['texture_type_default_notes'] += 1
            elif note.startswith('image handle ') and note.endswith('has no format in the answer table, using R8G8B8A8Unorm'):
                counts['image_format_default_notes'] += 1
            elif note.startswith('c1 read out of bounds '):
                counts['c1_out_of_bounds_notes'] += 1
            elif note.startswith('translator: '):
                counts['translator_notes'] += 1
            else:
                counts['other_notes'] += 1
    return {'status': 'unverified', 'counts': counts,
            'limitations': ['Note categories can overlap and may omit silent defaults.',
                            'Build records and reflections do not verify library identity, shader correctness or gameplay.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='private base-reflection and build-record directory')
    args = parser.parse_args(argv)
    try:
        result = audit(args.directory)
    except (OSError, ValueError, TypeError):
        print('Unable to audit the supplied build records and reflections.', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
