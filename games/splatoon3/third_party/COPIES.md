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

## Layered-clear follow-up

The layered attachment-clear helper and standalone-clear changes in
`runtime/gfx/nvn/nvn_mtl.m`, and `runtime/gfx/tests/t_clear_layers.m`, are adapted
from seedds/nxnative commit `ffdf67de29886de054f3daa3db87117e36faeaa3`
(PR #808, co-authored by Riski Aditiawarman). The raw texture-dump extension
and unrelated store-tracking changes were not imported in this step. The
retained MIT license is `nxnative/LICENSE` (copyright 2026 seedds).
These synthetic tests demonstrate layer preservation semantics on this Mac;
they do not establish a Splatoon 3 visual repair.

## Image-only attachment store experiment

The image/raster bookkeeping and synthetic image-store fixture are adapted from
seedds/nxnative `aea257b990db4443f861baf357b4020eb31ba74a` (PR #730), under
`nxnative/LICENSE`. The local rule preserves ordinary unwritten loaded
attachments, and records selected pipeline output mapping before it is reset.
The fixture fails 4 pixel checks without the rule and passes 106 checks with it.
The rule did not activate in the observed Splatoon city/Crater run and is not
established as a Crater correction. Bindless aliases are conservative; possible
image writes are not proof that a particular attachment was actually written.

## CPU-written 3D texture first-use candidate

The 3D extension of `tex_cpu_content` and literal regression are adapted from
seedds/nxnative `6a16b7d3c52d40e8dd6c9d927da92fb943309609` (PR #1050), under
`nxnative/LICENSE`, co-authored by Dorkington and Haseenesss. The test checks
4x4x4 RGBA8 content and exclusion controls; 17 checks pass, versus 2 baseline
failures. This is the upstream rule for the observed games, not a general NVN
render-target classification: a GPU-written 3D texture with neither IMAGE nor
COMPRESSIBLE can still be misclassified. The rule is experimental here and its
Splatoon effect must be verified separately.
