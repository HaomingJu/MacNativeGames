#!/usr/bin/env python3
"""Audit full-build log summaries; this does not verify shader correctness."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

TITLE_ID = '0100C2500FC20000'
_SHADERS = re.compile(r'^shaders (\d+): ok (\d+),\s*(.*)$')
_VARIANTS = re.compile(r'^variant cache: generated (\d+), hit (\d+), rebuilt (\d+), compiled (\d+)$')
_LIBRARIES = re.compile(r'^(shadow-input|alpha test|logic operation|pulling) libraries \([^)]*\): (\d+) generated, (\d+) failed to compile, (\d+) (?:not generated|pixel shaders without).*$')
_BINDINGS = re.compile(r'^shaders with a binding whose slot was not decoded (\d+), with an unrecognized binding kind (\d+) \(loading them at run time prints \[RED\] lines\)$')
_DRIVER = re.compile(r'^shaders reading driver segments at run time \d+ \(c0 \d+, c2 \d+\); reading what the replay layer cannot fill (\d+)$')
_MESH = re.compile(r'^mesh libraries \([^)]*\): (.*)$')
_METAL = re.compile(r'^Metal cache: .*\bmac \d+ reused, \d+ compiled(?:, \d+ filled from earlier builds)?(?:;.*)?$')
_UNANSWERED = re.compile(r'^\s+queries without an answer\s+(\d+)\s+.*$')
_TRANSLATOR = re.compile(r'^\s+translator\s+(\d+)\s+in\s+(\d+)\s+shaders\s+(.*)$')
_STAMP = re.compile(r'^library stamp: game ([0-9A-F]{16}), inputs ([0-9a-f]{12})$')
_C1 = re.compile(r'^c1_full\.tsv: not proven bounded: (\d+) shaders$')
_CB = re.compile(r'^cb_extent\.tsv: bounded uniform reads: (\d+) slots; storage slots never written: (\d+); (\d+) shaders$')
_START = re.compile(r'^Shader build started; monitored process \d+$')
_EXIT = re.compile(r'^Shader tool exit code: (\d+); inspect the build log for per-shader failures$')
_DROP_WRITE = re.compile(r'failed to (?:find|reserve) storage buffer for global memory operation\s+["\'](?:store|atomic[^"\']*)["\']', re.I)
_DANGEROUS_TRANSLATOR = re.compile(r'\b(?:fail(?:ed|ure)?|unsupported|unhandled|invalid|removed|missing|unknown|unresolved|unrecognized|cannot)\b', re.I)


def audit(build_lines, supervisor_lines):
    """Return aggregate findings only. Never emit paths, shader keys or source."""
    seen = Counter()
    errors = set()
    risks = set()
    data = {'shader_total': None, 'shader_ok': None,
            'reported_query_note_sum': 0, 'reported_translator_notes': 0,
            'reported_translator_categories': 0,
            'unproven_c1_shaders': None, 'failed_variant_compiles': 0}
    metadata_order = []
    start_count = 0
    exit_codes = []

    for raw in supervisor_lines:
        line = raw.rstrip('\r\n')
        if _START.fullmatch(line):
            start_count += 1
        if match := _EXIT.fullmatch(line):
            exit_codes.append(int(match.group(1)))
        if line.startswith('Stopping shader build:'):
            errors.add('The build supervisor stopped the build.')
    if start_count != 1 or len(exit_codes) != 1 or exit_codes[0] != 0:
        errors.add('A unique successful supervisor exit record is required.')

    for raw in build_lines:
        line = raw.rstrip('\r\n')
        if not line:
            continue
        if (line.lstrip().startswith('[RED]') or 'Traceback (most recent call last)' in line
                or re.search(r'\b(?:fatal )?error:', line, re.I)):
            errors.add('The build log contains an error diagnostic.')
        if match := _SHADERS.fullmatch(line):
            seen['shaders'] += 1
            total, ok, rest = int(match.group(1)), int(match.group(2)), match.group(3)
            data['shader_total'], data['shader_ok'] = total, ok
            if total <= 0 or ok != total or rest.strip():
                errors.add('The shader summary is incomplete or reports failures.')
        elif match := _VARIANTS.fullmatch(line):
            seen['variants'] += 1
            generated, hit, rebuilt, compiled = map(int, match.groups())
            if hit + rebuilt != generated or compiled != rebuilt:
                errors.add('The generated variant summary is incomplete or reports failed compiles.')
        elif match := _LIBRARIES.fullmatch(line):
            name, _generated, failed, missing = match.groups()
            seen['library:' + name] += 1
            failed, missing = int(failed), int(missing)
            data['failed_variant_compiles'] += failed
            if failed:
                errors.add('One or more variant libraries failed to compile.')
            if missing and name in ('shadow-input', 'pulling'):
                risks.add('Some optional vertex variants were not generated.')
        elif match := _BINDINGS.fullmatch(line):
            seen['bindings'] += 1
            if any(map(int, match.groups())):
                errors.add('One or more shader bindings were not decoded.')
        elif match := _DRIVER.fullmatch(line):
            seen['driver'] += 1
            if int(match.group(1)):
                errors.add('One or more shader driver reads cannot be filled.')
        elif match := _MESH.fullmatch(line):
            seen['mesh'] += 1
            summary = match.group(1)
            if summary != 'none':
                fields = [re.fullmatch(r'(built|missing a library|not composed|failed to compile) (\d+)', item.strip())
                          for item in summary.split(',')]
                if any(field is None for field in fields):
                    errors.add('The mesh variant summary is not understood.')
                elif any(field.group(1) != 'built' and int(field.group(2)) for field in fields):
                    errors.add('One or more mesh variants could not be generated.')
        elif _METAL.fullmatch(line):
            seen['metal'] += 1
        elif match := _UNANSWERED.fullmatch(line):
            data['reported_query_note_sum'] += int(match.group(1))
        elif match := _TRANSLATOR.fullmatch(line):
            occurrences, _shaders, note = match.groups()
            data['reported_translator_categories'] += 1
            data['reported_translator_notes'] += int(occurrences)
            if _DROP_WRITE.search(note):
                errors.add('The translator reported unresolved global memory writes.')
            elif _DANGEROUS_TRANSLATOR.search(note):
                errors.add('The translator reported an unresolved or invalid operation.')
            else:
                risks.add('The translator reported notes requiring review.')
        elif line.lstrip().startswith(('translator ', 'queries without an answer')):
            errors.add('A query or translator summary record is incomplete.')
        elif match := _STAMP.fullmatch(line):
            seen['stamp'] += 1
            metadata_order.append('stamp')
            if match.group(1) != TITLE_ID:
                errors.add('The logged library stamp is for a different game.')
        elif match := _C1.fullmatch(line):
            seen['c1'] += 1
            metadata_order.append('c1')
            data['unproven_c1_shaders'] = int(match.group(1))
        elif _CB.fullmatch(line):
            seen['cb'] += 1
            metadata_order.append('cb')
        elif line.startswith('no library stamp:'):
            errors.add('A partial build did not produce a full library stamp.')
    required = ('shaders', 'variants', 'bindings', 'driver', 'stamp', 'c1', 'cb', 'mesh', 'metal',
                'library:shadow-input', 'library:alpha test',
                'library:logic operation', 'library:pulling')
    if any(seen[name] != 1 for name in required) or metadata_order != ['stamp', 'c1', 'cb']:
        errors.add('Required full-build summary or metadata records are missing or ambiguous.')
    if data['reported_query_note_sum']:
        risks.add('Some shader queries may use default answers; shader behavior is unverified.')
    if data['unproven_c1_shaders']:
        risks.add('Some shaders have constant-buffer access bounds that were not proven.')
    if data['reported_translator_categories'] >= 12:
        errors.add('The translator note summary may be truncated; individual notes were not checked.')
    # nxnative prints only the eight most common query categories and the twelve
    # most common translator notes. Absence of a printed warning is not a proof.
    risks.add('The log lists only the most common query and translator note categories.')
    risks.add('Some unresolved address branches may not produce a translator warning.')
    risks.add('Log records alone do not verify library files, stamp contents, rendering or gameplay.')
    return {'status': 'failed' if errors else 'unverified',
            'summary_checks_passed': not errors, 'counts': data,
            'errors': sorted(errors), 'risks': sorted(risks)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-log', type=Path, required=True, help='full shader build log')
    parser.add_argument('--supervisor-log', type=Path, required=True, help='build supervisor log')
    args = parser.parse_args(argv)
    try:
        with args.build_log.open(encoding='utf-8', errors='replace') as build, \
                args.supervisor_log.open(encoding='utf-8', errors='replace') as supervisor:
            result = audit(build, supervisor)
    except (OSError, ValueError):
        print('Unable to read the supplied logs.', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result['summary_checks_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
