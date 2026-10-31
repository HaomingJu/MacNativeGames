# Source copies

`tools/identity.py` and `tools/extract_exefs.py` originate from
`games/acnh/tools/identity.py` and `games/acnh/tools/extract_exefs.py` from
MacNativeGames commit `933b6a0d1438de160208a0a13eb5e8d7a2cb8094`. Their MIT
license is retained in `LICENSE` next to this document. The preflight calls
only this directory's copies; no other game directory is accessed at runtime.
The identity reader has been changed to parse the verified CNMT content table
and check the selected Program NCA against its content ID, size and full
SHA-256. The extractor now writes its manifest exclusively inside the new
output directory instead of replacing a file in its parent directory.
The `cryptography` Python package is an external dependency and retains its own
license; it is not distributed in this directory.
