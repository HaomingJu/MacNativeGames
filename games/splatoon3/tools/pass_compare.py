#!/usr/bin/env python3
"""Compare passdump records without publishing resource or shader identifiers.

The input logs remain private. Counts describe recorded host events, not GPU
execution, timing, image quality, or a synchronized screenshot. A pass without
a recorded color attachment is included with an empty attachment list.
"""

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
import re
import sys


LINE = re.compile(r'^\[pass\] F(\d+) ([Pj]) (\d+) (.*)$')
COLOR = re.compile(
    r'^c(\d+) ser=\d+ fmt=(\d+) (\d+)x(\d+) ms(\d+) lv(\d+) sl\d+ '
    r'(load|clear|dontcare)(?:\s|$)'
)
DRAW = re.compile(r'^draw-entry\s+.*?\bfs=(\S+)')
FRAME_RANGE = re.compile(r'^(\d+)(?::(\d+))?$')


@dataclass
class Pass:
    attachments: dict = field(default_factory=dict)
    draws: int = 0


def parse_range(value):
    match = FRAME_RANGE.fullmatch(value)
    if not match:
        raise argparse.ArgumentTypeError('use FRAME or FIRST:LAST')
    first = int(match.group(1))
    last = int(match.group(2) or first)
    if last < first:
        raise argparse.ArgumentTypeError('last frame must be at least first frame')
    return first, last


def read_frames(path, interval):
    """Stream selected log events; never return raw lines or input paths."""
    first, last = interval
    frames = {}
    shaders = set()
    with open(path, encoding='utf-8', errors='replace') as source:
        for line in source:
            match = LINE.match(line)
            if not match:
                continue
            frame = int(match.group(1))
            if not first <= frame <= last:
                continue
            event, number, body = match.group(2), int(match.group(3)), match.group(4)
            if event == 'P':
                # Depth-only and attachment-less passes have no color records
                # but still belong in the recorded pass count.
                p = frames.setdefault(frame, {}).setdefault(number, Pass())
                attachment = COLOR.match(body)
                if not attachment:
                    continue
                slot, fmt, width, height, samples, level = map(int, attachment.groups()[:6])
                data = (slot, fmt, width, height, samples, level, attachment.group(7))
                old = p.attachments.get(slot)
                if old is not None and old != data:
                    raise ValueError('conflicting color attachment records')
                p.attachments[slot] = data
            else:
                draw = DRAW.match(body)
                if not draw:
                    continue
                p = frames.setdefault(frame, {}).setdefault(number, Pass())
                p.draws += 1
                if draw.group(1) != '-':
                    shaders.add(draw.group(1))
    if not frames:
        raise ValueError('no pass records in selected frame range')
    return frames, shaders


def signature_counts(frames):
    signatures = Counter()
    for passes in frames.values():
        for p in passes.values():
            signatures[(tuple(sorted(p.attachments.values())), p.draws)] += 1
    return signatures


def signature_row(attachments, draws):
    return {'color_attachments': [
        {'slot': a[0], 'format': a[1], 'width': a[2], 'height': a[3],
         'samples': a[4], 'level': a[5], 'load': a[6]} for a in attachments
    ], 'draw_entries': draws}


def summarize(frames, interval=None):
    signatures = signature_counts(frames)
    rows = []
    for (attachments, draws), occurrences in sorted(signatures.items()):
        rows.append({**signature_row(attachments, draws), 'pass_occurrences': occurrences})
    result = {'observed_frames': len(frames),
              'recorded_passes': sum(len(p) for p in frames.values()),
              'draw_entries': sum(p.draws for passes in frames.values() for p in passes.values()),
              'pass_signatures': rows}
    if interval is not None:
        requested = interval[1] - interval[0] + 1
        result.update(requested_frames=requested, missing_frames=requested - len(frames),
                      all_frames_observed=len(frames) == requested)
    return result


def compare(left, right, left_interval, right_interval):
    left_frames, left_shaders = left
    right_frames, right_shaders = right
    left_counts, right_counts = signature_counts(left_frames), signature_counts(right_frames)
    differences = []
    for key in sorted(left_counts.keys() | right_counts.keys()):
        if left_counts[key] != right_counts[key]:
            differences.append({**signature_row(*key), 'left_occurrences': left_counts[key],
                                'right_occurrences': right_counts[key]})
    return {'left': summarize(left_frames, left_interval), 'right': summarize(right_frames, right_interval),
            'pass_signature_differences': differences,
            'fragment_shader_counts': {
                'shared': len(left_shaders & right_shaders),
                'left_only': len(left_shaders - right_shaders),
                'right_only': len(right_shaders - left_shaders),
            },
            'limitations': ('Counts cover selected recorded events only and are not normalized by '
                            'frame count. A frame is observed when it contains a parsed pass or draw '
                            'record; this does not prove the frame log is complete. Draw entries do '
                            'not prove GPU execution; screenshots and recorded frames may not be '
                            'synchronized.')}


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unrecognized arguments; those can contain
        # shader identifiers, paths or other private input.
        self.exit(2, 'pass comparison failed: invalid arguments\n')


def main(argv=None):
    parser = PrivateArgumentParser(description=__doc__)
    parser.add_argument('left_log')
    parser.add_argument('right_log')
    parser.add_argument('--left-frames', required=True, type=parse_range)
    parser.add_argument('--right-frames', required=True, type=parse_range)
    args = parser.parse_args(argv)
    try:
        result = compare(read_frames(args.left_log, args.left_frames),
                         read_frames(args.right_log, args.right_frames), args.left_frames, args.right_frames)
    except (OSError, ValueError):
        # Paths and exception text can contain private information.
        print('pass comparison failed: input unavailable or invalid', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
