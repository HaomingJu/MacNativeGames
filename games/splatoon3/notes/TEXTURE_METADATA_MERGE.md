# Texture metadata publication

`ResourceManager.TextureMeta` is a value type. Re-registering a texture or image
previously saved `MergeTextureMeta(meta, existingMeta)` only in the resource
dictionary. The declaration subsequently added to `ShaderProperties` still used
the unmerged local `meta`. Exported descriptors and shader declarations could
therefore disagree about sampler type or accumulated usage flags.

The local correction assigns the merge result to `meta`, then stores that same
value in the dictionary. Declaration construction now receives the same result.
It preserves the existing binding, first-accurate-type preference, flag union
and resource-key policy. This is an independent local correctness fix.

The [public CPU regression](../../../tests/resource_manager_merge/README.md)
uses actual ResourceManager, ShaderProperties and descriptor classes with
self-authored literal registrations. Its unused GLSL resource-loader dependency
always throws if invoked; no merge algorithm is copied. The 16 cases cover
sample/query order, type selection, accumulated texture and image flags, and
separate resource keys. With .NET SDK 10.0.403, both controlled source trees
restored and built successfully and each ran 466 checks. The corrected tree had
zero failures; reversing only the two-line fix produced 12 assertion failures.
The source hashes remained unchanged during execution.

Query-only resources without an accurate registration retain their existing
behavior. `SetUsageFlagsForTextureQuery` is a separate update path outside this
fix. Decoder coverage, GPU output and game visuals were not tested by this
fixture. A causal connection to the game's rendering fault, and its visual
repair, remain unproven.

## Lod shape priority

Lod registrations carry the instruction's texture shape, while an offline size
query can use a guessed type. Treating both as equally uncertain lets a later
size query replace a known 3D Lod shape with a default 2D type.

Lod cannot simply become fully accurate: it does not encode the Shadow modifier.
For a single binding, Lod2D followed by a depth-compare Sample2D must retain the
sample's complete type, including Shadow. Marking Lod fully accurate instead
preserves the earlier non-shadow type under the existing first-accurate rule.

The separate shape-priority candidate adds `LodKnownType`, meaning the entry has
seen a non-None shape-bearing Lod registration. It keeps `AccurateType`'s original
meaning and prioritizes full sample/image information over Lod shape, then Lod
shape over query fallback. Both knowledge flags accumulate, while type selection
uses their pre-merge values. Binding allocation, resource keys and usage-flag
union are unchanged. The first fully accurate registration still wins against
another fully accurate registration.

An isolated three-arm CPU comparison used the same 34 literal cases and 1,138
checks per arm. All three restored and built successfully with .NET SDK 10.0.403:

| ResourceManager variant | Assertion failures | Test exit |
| --- | ---: | ---: |
| Existing metadata-publication correction | 4 | 1 |
| Control marking Lod fully accurate | 22 | 1 |
| Lod shape-priority candidate | 0 | 0 |

The baseline failures are declaration/descriptor type mismatches after Lod3D is
followed by a default 2D size query. The full-accuracy control exposes Shadow and
full-sample-precedence regressions. The added cases cover both registration
orders for 2D, 2D-array and cube Shadow samples, adjacent queries, and explicit
shape-priority boundaries. Conflicting 2D/3D sample/Lod rows test the policy;
they do not assert a valid game's simultaneous use of incompatible shapes.
Original and prepared source hashes remained unchanged during execution.

These results establish literal ResourceManager behavior only. They do not
execute the decoder, full binding-table optimization, generated shader backend,
GPU or game. Query-only resources with no accurate sample or Lod shape still
retain their existing fallback. A connection to the Crater corruption remains
unproven, and no visual repair follows from these CPU results.

An additional public-source fixture used the actual port fork's `GetTextureTypes`
and `TryTableHandle` methods: 31 cases and 139 checks per arm. The baseline had
four expected shape assertions fail, the full-accuracy control had 24 failures,
and the separate shape-priority candidate had none. This preserves the fork's
existing filtering scope; those methods are not part of the vendored subset.

A separate self-authored backend comparison emitted 18 GLSL/SPIR-V modules and
passed 184 structural checks. Cross emitted a 2D LOD argument with its third
coordinate discarded for the affected baseline case, and a full 3D argument for
the candidate. The six candidate cases produced two different MSL sources; both
compiled and linked with Metal. The Shadow controls produced identical MSL
across all three versions despite their GLSL declaration difference, so this
experiment does not establish a Metal failure in the full-accuracy control.
No GPU execution or game-visual correctness follows from these compiler checks.
