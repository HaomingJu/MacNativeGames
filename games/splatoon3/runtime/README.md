# Experimental host and rewriter

This is a source-only starting point for Splatoon 3 on macOS. The host builds
for Apple silicon, but this folder does **not** build a game app, verify a game
version, generate shaders, or provide a supported runtime. The profile's memory
and address-space values are provisional. It does not register a game build.
Do not use this profile as evidence of compatibility or save safety.

To compile the host without game files or keys, from this directory run:

```sh
make -C host GAME=0100C2500FC20000
```

The host tests are synthetic and do not require game files or keys:

```sh
make -C host/tests GAME=0100C2500FC20000 run
```

The provisional profile enables the existing conditional-render implementation
because the offline opening reaches the character-creation screen with it. A
replay test covers synthetic condition changes, clear state and draw dispatch;
the enabled draw deliberately has no program, so an expected diagnostic appears.
These tests do not establish GPU occlusion-query semantics, picture correctness
or reliable gameplay. Run the synthetic graphics tests with:

```sh
make -C gfx/tests check
```

The cube-to-cube-array texture view has a separate synthetic Metal GPU test,
including mip, face range, swizzle, cache and incompatible-backing cases:

```sh
make -C gfx/tests GAME=0100C2500FC20000 check
```

The offline NSO rewriter is included with its own imports and requires the
Python dependencies in `requirements.txt`. Its synthetic input checks run with
`python3 -m unittest discover -s tests -v`. It does not provide an input-version
gate on its own. The [experimental rewrite workflow](../REWRITE_EXEFS.md) uses
the game's input pins and private snapshots, but a complete build workflow is
not yet provided. The SDK-wide rules can change allocation behavior; an
instruction match does not by itself demonstrate safety for this game.

The translator, shader tables and app packaging are not part of this subset.
Source provenance and licenses are described in [THIRD_PARTY.md](THIRD_PARTY.md).
