# Experimental merged RomFS extraction

This is an experimental, macOS-only input-preparation step. It does **not**
build an app, translate shaders, or establish compatibility. The wrapper has
synthetic tests and its pinned upstream extractor has been compiled and checked
against a malformed synthetic container. One controlled run of the internal
function with the observed base and update completed, and the resulting 22,837
files were compared byte-for-byte with a separately extracted view of the same
inputs. This exercises one valid-input path, but does not establish authenticity
or error handling for damaged NCA data. NCA RSA signatures and content outside the
Program NCA are not verified by the preliminary identity check. A separate
private test of the pinned extractor accepted an APFS clone of the observed
update, then rejected that clone after one known-read encrypted data byte was
changed; the original files' hashes and identities remained unchanged. The
rejection occurred during integrity verification, before a completed manifest
was produced. An opt-in private regression test also checks that the wrapper
rejects an independently supplied corrupted Program NCA at its CNMT preflight
without invoking the extractor or publishing a result. These checks cover
neither every NCA type nor LibHac's image-writing failure path through the
wrapper; a synthetic NCA and automated image-mode integrity regression remain
outstanding. The command-line entry point therefore remains disabled and exits without
extracting anything. Do not use this code as a release build workflow.

Provide original base and update packages and keys from your own console,
the .NET 10 SDK `dotnet` executable, and a local LibHac 0.19.0 NuGet package.
The package must match SHA-256
`1431267861db5ff68216315b164f10c0edab4df162cedf5429bf8a143b76de19`.
The wrapper restores only this local package under a private `HOME` and a
process sandbox that denies network access and writes outside its private
working directory; it does not fetch dependencies. Python needs
the packages in the top-level `requirements.txt`.

The internal `extract_romfs.extract()` function is retained for controlled
maintainer experiments with explicit `Path` arguments for base, update, keys,
LibHac package, .NET executable and output. It is not an enabled user interface.

The output parent must exist outside all Git worktrees and `new-extraction`
must not already exist. The wrapper reserves it exclusively and takes private
input snapshots, preferring APFS clones. It checks title, update metadata and
the selected Program NCA against the CNMT, builds the pinned source and reads
the merged code and data sections using LibHac's integrity-checking mode. It
rejects an extractor error or `[RED]` diagnostic, an invalid or empty DMROMFS1
image, and extracted update modules that differ from this directory's version
pins. It rechecks the private inputs and source fingerprints before publishing
`new-extraction/result` by exclusive atomic rename. It never passes upstream's
`--allow-damaged` option. It polls the output volume and stops its child
processes when it observes less than a 15 GiB reserve; the polling cannot
guarantee an instantaneous free-space threshold. A forced interruption can
leave a private working directory containing input snapshots, including keys;
never treat it as a completed result, and delete that temporary directory when
appropriate.

`result/RomFS.img` and its provenance record contain game-derived material and
must not be committed or shared. Raw subprocess logs are kept only in the
temporary working directory and discarded, because a dependency error could
include a key line. The DMROMFS1 index
check verifies structure and bounds, not every byte's authenticity; the
extractor's integrity checks do not verify NCA RSA signatures. The SDK
executable's digest is recorded, but not a complete digest of the SDK tree.
Do not invoke the imported upstream extractor directly for this workflow: its
generic CLI includes overwrite and damaged-data modes that this wrapper does
not expose. Keys and source packages remain untouched.

Synthetic tests require no game files:

```sh
python3 -m unittest discover -s tests -p 'test_extract_romfs.py' -v
```

The optional `PrivateCorruptionTests` case accepts paths through
`SPLATOON3_TEST_VALID_BASE`, `SPLATOON3_TEST_VALID_UPDATE`,
`SPLATOON3_TEST_CORRUPT_UPDATE`, `SPLATOON3_TEST_PRIVATE_KEYS`,
`SPLATOON3_TEST_DOTNET`, and `SPLATOON3_TEST_LIBHAC`. The damaged update must
be an already-corrupted private copy with a distinct filesystem identity; the
test only reads the supplied inputs. It checks the healthy inputs first and
requires the specific Program NCA hash mismatch from the damaged input. Keep
the original package unchanged and never distribute either copy.
