# Splatoon 3: experimental bring-up

This is an early input-identity check and native runtime source skeleton,
**not a playable port or a game build**. The preflight checks an original base
game and an update labelled 11.2.0 from your own Switch, using your own keys.
Game content, keys and saves stay outside this repository and must not be
shared or committed.

Requires Python 3.10+ and the `cryptography` package (`requirements.txt`). From
this directory:

```sh
python3 preflight.py --base /path/to/base.nsp --update /path/to/update.nsp --keys /path/to/prod.keys
```

The base may be an NSP or a single-title XCI; mixed-title metadata is rejected.
The update must be a separate NSP. The check validates the container layout,
selected Program and Meta identities, the CNMT metadata's hash tree, and the
selected Program NCA's content ID, size and SHA-256 against its CNMT entry. The
expected raw base and update CNMT versions are 0 and 2686976. It does not verify
NCA RSA signatures, all content files,
the complete RomFS, or the game's displayed version. The raw update version was
observed from a package labelled 11.2.0; no runtime compatibility is claimed.
The separate [ExeFS check](EXEFS_CHECK.md) verifies the exact original modules
observed during bring-up. It is not yet connected to a game build workflow.
The [experimental rewrite workflow](REWRITE_EXEFS.md) validates private
snapshots before rewriting the update modules; it does not build an app.
An experimental [merged RomFS extraction skeleton](EXTRACT_ROMFS.md) is
included for controlled tests; its command-line entry point is disabled pending
end-to-end NCA integrity validation.
The [shader build audit](SHADER_AUDIT.md) checks build-log summaries for
translation failures and reports unresolved risks; it does not verify images.
Requirements and unresolved work for a future Mac package are recorded in
[MAC_PACKAGE_SAFETY.md](MAC_PACKAGE_SAFETY.md); no package builder is included.

The default tests use synthetic data and require no game files or keys. Install
both `requirements.txt` and `runtime/requirements.txt` first. Some host tests
require macOS and clang; an optional extractor test also needs an explicitly
provided local .NET SDK and LibHac package. A separate opt-in private-input
test is described in `EXTRACT_ROMFS.md`.

```sh
python3 -m unittest discover -s tests -v
```

Copied source and license: [third_party/COPIES.md](third_party/COPIES.md).
The [runtime instructions](runtime/README.md) describe the experimental host,
rewriter, their tests, and [source licenses](runtime/THIRD_PARTY.md). The
[bring-up notes](BRINGUP.md) record the investigation and outstanding work;
they do not imply that this directory can build a validated playable app.
