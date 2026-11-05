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
