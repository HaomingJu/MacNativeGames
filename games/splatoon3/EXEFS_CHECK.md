# Experimental ExeFS identity check

Run the preflight separately on the original base and update packages first.
After extraction to private directories, compare the six original NSO files
against the observed input manifest:

```sh
python3 check_exefs.py --base-exefs /private/base/exefs --update-exefs /private/update/exefs
```

The check reads each `main`, `sdk` and `rtld` from both directories; it verifies
the whole-file size and SHA-256, the NSO header, and all 32 bytes of its build
ID. It does not write files or use keys. The recorded update was labelled
11.2.0 and has raw CNMT version 2686976; its displayed version was not
independently verified. A different version or repacked module will fail.

Only these six modules are checked: other ExeFS entries, RomFS, original
package authenticity and gameplay compatibility are outside this check. This
standalone check does not guarantee that later access reads the same bytes.
The separate [experimental rewrite workflow](REWRITE_EXEFS.md) snapshots and
rechecks the modules before using the local rewriter; it is not a complete game
build or a supported port.
