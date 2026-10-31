# Experimental ExeFS rewrite

This macOS-only diagnostic rewrites the observed update's `main` and `sdk` for
the local experimental host. It does not build an app, establish compatibility,
provide a validated shader library, handle RomFS, or verify gameplay or saves.
The SDK-wide rules may modify allocation behavior and remain unvalidated for
this game.

First use `preflight.py` on your original packages and extract their original
ExeFS modules to private directories. Install the Python dependencies listed in
`runtime/requirements.txt`. Then from this directory run:

```sh
python3 rewrite_exefs.py --base-exefs /private/base/exefs --update-exefs /private/update/exefs --output /private/new-rewrite
```

The output parent must exist, and `new-rewrite` must not already exist. Output
inside a Git worktree is rejected. The command creates a mode-0700 private
working directory, copies only the six named original modules, validates their
entire hashes, lengths, NSO headers and build IDs against the existing observed
input manifest, and invokes only this game's rewriter on the update copies.
Snapshot contents and local rules are checked again before publishing; original
inputs are never patched. A nonzero exit, a rewriter `[RED]` diagnostic or a
missing output prevents publication. On success `new-rewrite/result` is
published with macOS's exclusive atomic directory rename. An interrupted run
may leave a private working directory, which must not be treated as a result.

The rewriter's `build_src.sha256`, extra local source and input fingerprints,
tool versions, rewrite logs and output hashes accompany the result. They are
diagnostic records, not proof of authenticity or a substitute for a supported
game-version build. The output contains game-derived code: keep it private and
never commit it. A future complete build must integrate this check and establish
the validity of its patches, graphics, app packaging and save behavior.

Synthetic workflow tests, including failure and no-overwrite cases, require no
game files:

```sh
python3 -m unittest discover -s tests -v
```
