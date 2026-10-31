# Audit an experimental shader build

`audit_shader_build.py` checks the **logs** of a complete macOS shader build
supervised by the private `run_full_shader_build.py` workflow. It is read-only:
it does not run a game, build a shader, modify the logs or inspect game files.

```sh
python3 audit_shader_build.py --build-log /private/shader-build.log --supervisor-log /private/supervisor.log
```

The tool requires the supervisor's unique successful exit record, a complete
build summary, variant summaries, and ordered records of the game-specific
library stamp and generated metadata. It fails closed when those records are
missing, ambiguous, truncated or report errors. It also fails when the log
reports an unresolved storage write, failed variant compilation, unknown
shader binding or driver read that cannot be filled. The report contains
aggregate numbers and fixed messages only; it does not print shader keys,
shader code or input log paths.

`reported_query_note_sum` adds the counts of the query-note categories printed
in the build summary. It is neither a count of actual queries nor a count of
distinct shaders: for example, a shader with no answer-table row contributes
one note even if no query was made, and can also contribute texture-query notes.
The categories can overlap, and the upstream summary lists only its eight most
common query and twelve most common translator-note categories. Defaults, omitted optional
vertex variants and unproven c1 bounds are explicitly marked as unverified
risks. If the translator summary reaches its 12-category limit, the check
fails because additional warnings may have been omitted. A process exit code
of 0 means the required log checks passed; the JSON
status remains `unverified`, because the tool neither opens the library or
stamp files nor proves the full build's correctness, shader coverage, rendered
picture or gameplay. A nonzero exit reports a missing record or observed error.
Diagnostic reports derived from private game builds must stay outside Git.

`audit_shader_reflections.py` separately reads the private `_b_build.json` and
all base reflection JSON files in a build directory. It checks that successful
build records and reflections match, then prints fixed aggregate note counts
without paths, shader keys or note text:

```sh
python3 audit_shader_reflections.py /private/build-output
```

Unlike the build summary, this counts notes across every matching reflection,
including categories omitted from the summary. Categories may still overlap,
and a missing fact row does not prove that a query was made. The translator can
also silently choose some defaults. These counts do not validate the facts,
the shader libraries or the library stamp, or prove correct rendering. The
command fails on missing, duplicate, stale or malformed reflection records;
it does not alter them. Keep all game-derived inputs outside Git.

The reference translator's global-address analysis can also omit an unresolved
branch when another branch yields a candidate buffer, without producing the
zero-candidate warning. This is a source-level risk, not evidence that this
game takes such a branch. A log-only audit cannot detect that case; the
translator requires a separate completeness fix and synthetic IR tests.

Tests use synthetic log text and require no game data:

```sh
python3 -m unittest discover -s tests -p test_audit_shader_build.py -v
python3 -m unittest discover -s tests -p test_audit_shader_reflections.py -v
```
