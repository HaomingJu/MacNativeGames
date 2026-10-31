#!/usr/bin/env python3
"""Check the identity of Splatoon 3 inputs; this does not build or run the game."""

import argparse
import json
import sys
from pathlib import Path

from tools.identity import select_program

TITLE_ID = "0100C2500FC20000"
PATCH_ID = "0100C2500FC20800"
# The privately inspected update labelled 11.2.0 declares this raw CNMT version.
# It does not establish the version displayed by the game or support for a port.
UPDATE_CNMT_VERSION = 2686976


def check_inputs(base: Path, update: Path, keys: Path) -> dict:
    """Reject ambiguous, wrong-title and wrong-version metadata before a build.

    The selected metadata section's hash tree and its Program NCA content ID,
    size and complete SHA-256 are checked by select_program. Neither RSA
    signatures nor all other content NCAs / RomFS are verified here.
    """
    identities = {}
    for role, source, version, content, metadata in (
        ("base", base, 0, "application", [TITLE_ID]),
        ("update", update, UPDATE_CNMT_VERSION, "patch", [PATCH_ID]),
    ):
        result = select_program(source, keys, TITLE_ID)
        expected = {"title_id": TITLE_ID, "package_kind": role,
                    "metadata_title_ids": metadata, "cnmt_version_raw": version,
                    "cnmt_content_type": content}
        for field, value in expected.items():
            if result.get(field) != value:
                raise ValueError(f"{role}: unsupported or unverified {field}")
        identities[role] = result
    return {"status": "pass", "scope": "identity, CNMT hash tree and Program NCA hash; NCA signatures and full content not verified",
            "inputs": identities}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="your base game NSP or single-title XCI")
    parser.add_argument("--update", required=True, type=Path, help="your update NSP")
    parser.add_argument("--keys", required=True, type=Path, help="your Switch keys file")
    args = parser.parse_args(argv)
    try:
        result = check_inputs(args.base, args.update, args.keys)
    except (OSError, ValueError) as error:
        print(f"preflight failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
