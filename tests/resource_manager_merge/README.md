# ResourceManager metadata merge regression

This CPU-only console fixture compiles the actual vendored shader implementation
into the test assembly. It calls `ResourceManager.GetTextureOrImageBinding`
directly and compares declarations in `ShaderProperties` with the exported
resource descriptors. It does not copy the merge algorithm or use an external
translator DLL. Code, constant-buffer and resource-table queries throw; all
registrations, types, formats and handles are self-authored literals.

The test-only `EmbeddedResources.ReadAllText` dependency throws if invoked. This
isolates the unused GLSL resource loader without pulling its stream-pool package
dependencies into the test. ResourceManager, ShaderProperties and resource
descriptors remain the actual vendor classes. GLSL generation is outside this
fixture's scope; no loader implementation or merge algorithm is copied.

The 16 cases cover sample/query ordering, integer-coordinate and image usage
flags, query-only controls, separate array and scalar resources, and the existing
first-accurate-type policy for textures and images in both orders.
Assertions run after every registration, so a later operation cannot hide an
earlier inconsistent declaration. Expected types and flags are explicit values.

Use an installed stable .NET 10 SDK and Python 3.10 or newer. Choose an output
parent **outside the checkout**:

```sh
python3 tests/resource_manager_merge/run.py --output "${TMPDIR:-/tmp}/resource-manager-tests"
```

Supply `--dotnet /path/to/dotnet` when it is not on PATH. The runner chooses the
newest installed stable .NET 10 SDK, or the version selected by `--sdk-version`.
It records the actual version and scopes its `global.json` to the new output
directory. It never downloads an SDK. Validation used SDK 10.0.403; that patch
version is not required here.

The project has no package references. Restore uses the supplied empty package
source list and the installed SDK's framework references. Restore/build obj,
bin, packages, CLI home, logs and temporary files all stay under a new directory
inside `--output`. Subprocesses have a 120-second default limit each; use
`--timeout` to choose another limit up to 600 seconds. Build servers are disabled.
The runner disables first-run ASP.NET certificate generation with
`DOTNET_GENERATE_ASPNET_CERTIFICATE=false`; it does not manage existing certificates.
See [Microsoft's environment-variable documentation](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-environment-variables#dotnet_generate_aspnet_certificate).
No NativeAOT publish, production artifact update, asset access or GPU work occurs.
`result.json` records the real outcome; a failed build is not a passed test.

The controlled comparison restored and built both source trees successfully.
Each ran the same 16 cases and 466 checks: the corrected implementation had zero
failures (exit 0), while reverting only the two-line metadata fix produced 12
assertion failures (exit 1). Source hashes remained unchanged during both runs.
A build failure does not qualify as the expected negative result.

Run through the wrapper so generated files remain external. To repeat the
negative control, use separate source copies differing only in that correction;
keep the test inputs and selected SDK identical. Do not add a missing-SDK skip
to CI: install .NET 10 explicitly or report the missing prerequisite.

The guarantee is limited to publication from `GetTextureOrImageBinding`.
`SetUsageFlagsForTextureQuery` is another update path and is not changed here.
Preserving the existing flag union does not establish that every scaling flag
is ideal after a guessed type is corrected. This is a source correctness
regression, not a claim about decoder coverage, GPU output or game visuals.
