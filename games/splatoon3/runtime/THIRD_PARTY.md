# Experimental native host and rewriter sources

The source-only runtime subset comes from [seedds/nxnative](https://github.com/seedds/nxnative/tree/bfc7088152cd509b80ae5df8eac2b5a0580c8214),
commit `bfc7088152cd509b80ae5df8eac2b5a0580c8214` (MIT). Its license is
retained at [nxnative/LICENSE](../third_party/nxnative/LICENSE). The upstream
authors retain their copyrights. [nxnative/import-manifest.tsv](../third_party/nxnative/import-manifest.tsv)
records the original path and SHA-256 of each copied file; the files are
unmodified at import. The local change to `gfx/nvn/nvn_mtl.m` adds a checked
cube-to-cube-array texture view; the manifest records its upstream hash before
this change. `gfx/tests/t_host_stubs.c` is an unmodified upstream test helper;
the adjacent graphics tests and their Makefile are new local code. No upstream profiles
for other games, game data,
precompiled tools or generated binaries were copied.

The subset includes the host, its tests, graphics source needed to compile the
host, the NSO rewriter and its imports, the source of `tools/nx_extract`, the
profile reader, the Mac deployment target, and test sanitizer support.
`nx_extract` uses the separately supplied, MIT-licensed LibHac 0.19.0 NuGet
package (Alex Barney); the package is a build dependency, not redistributed.
The pinned extractor source is an upstream internal tool and includes modes
that are not accepted by this target's experimental wrapper. One controlled
run of the wrapper's internal function produced an image whose files matched a
separate extraction of the same real inputs. The public entry point remains
disabled pending automated corrupted-NCA and wrapper-failure tests; see
[EXTRACT_ROMFS.md](../EXTRACT_ROMFS.md).
`games/0100C2500FC20000/game.tsv` is a
new provisional profile, not an upstream game profile. The input modules,
generated shader tables, translated shaders, game saves, and keys are not
included. This subset alone does not build a playable game app.

The following separately licensed source dependencies and their notices are
retained in this directory:

- libvpx: [LICENSE](third_party/libvpx/LICENSE) and [PATENTS](third_party/libvpx/PATENTS).
- stb_vorbis: [LICENSE](third_party/stb_vorbis/LICENSE).
- Vulkan headers: [LICENSE.md](third_party/vulkan-headers/LICENSE.md), with
  [Apache-2.0](../third_party/nxnative/licenses/Apache-2.0.txt) and
  [MIT](../third_party/nxnative/licenses/MIT.txt) license texts. Those two
  texts are copied from upstream's `dm/gfx/tools/spirv_cross_bin/LICENSES`;
  no precompiled SPIRV-Cross tool is included.
- `gfx/nvn/include/nvn.h` carries its own MIT notice, naming h1k421.
- `gfx/nvn/nvn_tex.c` includes an algorithm ported from deko3d (zlib,
  Copyright 2018–2020 fincs). Its [license](../third_party/nxnative/licenses/deko3d.txt)
  is copied from `games/mk8d/third_party/licenses/deko3d.txt` at
  MacNativeGames commit `933b6a0d1438de160208a0a13eb5e8d7a2cb8094`; SHA-256
  `a0b4cee8af79009481c8dd619bf51c1c909f92893b44c51e0b6dfb27fb7edd83`.
- Parts of `gfx/nvn/nvn_mtl.m` are adapted from MacNativeGames under the
  [MIT license](third_party/macnativegames/LICENSE).

Capstone and LZ4 are separately installed Python dependencies; neither is
distributed here. The Metal shader translator and app packer are not included.
