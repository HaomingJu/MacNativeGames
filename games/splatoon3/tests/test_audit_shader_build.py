import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import audit_shader_build as audit


def full_log():
    return '''shaders 2: ok 2,
shader cache: hit 0, rebuilt 2
variant cache: generated 1, hit 0, rebuilt 1, compiled 1
shadow-input libraries (<key>_bv, dmsh_vin.py): 0 generated, 0 failed to compile, 0 not generated; 0 integer inputs shadowed, 0 of them with no other-sign shadow (attribute indices ran out)
alpha test libraries (<key>_ba, dmsh_alpha.py): 0 generated, 0 failed to compile, 1 pixel shaders without a float colour 0 alpha
logic operation libraries (<key>_bl, dmsh_logic.py): 0 generated, 0 failed to compile, 1 pixel shaders without integer colour outputs
pulling libraries (<key>_bp, dmsh_pull.py): 1 generated, 0 failed to compile, 0 not generated, 0 vertex shaders without stage inputs (none needed)
mesh libraries (<vertex>_<geometry>_m3, dmsh_mesh.py): none
Metal cache: mac 0 reused, 3 compiled
shaders reading driver segments at run time 0 (c0 0, c2 0); reading what the replay layer cannot fill 0
shaders with a binding whose slot was not decoded 0, with an unrecognized binding kind 0 (loading them at run time prints [RED] lines)
library stamp: game 0100C2500FC20000, inputs 0123456789ab
c1_full.tsv: not proven bounded: 0 shaders
cb_extent.tsv: bounded uniform reads: 1 slots; storage slots never written: 0; 2 shaders
'''


def supervisor(code=0):
    return ('Shader build started; monitored process 12\n'
            f'Shader tool exit code: {code}; inspect the build log for per-shader failures\n')


def run(build, sup=None):
    return audit.audit(build.splitlines(), (sup if sup is not None else supervisor()).splitlines())


class ShaderAuditTests(unittest.TestCase):
    def test_clean_full_summary_is_only_unverified(self):
        result = run(full_log())
        self.assertTrue(result['summary_checks_passed'])
        self.assertEqual(result['status'], 'unverified')
        self.assertEqual(result['counts']['shader_total'], 2)
        self.assertTrue(any('do not verify' in x for x in result['risks']))

    def test_default_queries_and_unproven_bounds_are_reported(self):
        log = full_log().replace('library stamp:', '  queries without an answer 5  private detail\nlibrary stamp:')
        log = log.replace('not proven bounded: 0 shaders', 'not proven bounded: 2 shaders')
        result = run(log)
        self.assertTrue(result['summary_checks_passed'])
        self.assertEqual(result['counts']['reported_query_note_sum'], 5)
        self.assertEqual(result['counts']['unproven_c1_shaders'], 2)
        self.assertTrue(any('may use default answers' in x for x in result['risks']))
        self.assertNotIn('private detail', json.dumps(result))

    def test_note_sum_does_not_claim_to_count_distinct_queries(self):
        # Upstream may count one shader both as lacking a table row and as
        # having a missing texture answer. Summary counts cannot de-duplicate.
        notes = ('  queries without an answer 2  not in the answer table, queries use defaults\n'
                 '  queries without an answer 1  texture handle example\n')
        result = run(full_log().replace('library stamp:', notes + 'library stamp:'))
        self.assertEqual(result['counts']['reported_query_note_sum'], 3)
        self.assertNotIn('reported_unanswered_queries', result['counts'])
        self.assertNotIn('texture handle example', json.dumps(result))

    def test_lost_store_is_failure_without_leaking_shader_data(self):
        warning = '  translator      5 in     1 shaders  Failed to find storage buffer for global memory operation "Store". SECRET_SHADER_0123456789abcdef\n'
        result = run(full_log().replace('library stamp:', warning + 'library stamp:'))
        self.assertFalse(result['summary_checks_passed'])
        self.assertIn('The translator reported unresolved global memory writes.', result['errors'])
        self.assertNotIn('SECRET_SHADER', json.dumps(result))
        self.assertNotIn('0123456789abcdef', json.dumps(result))

    def test_other_unresolved_translator_operation_is_failure(self):
        warning = '  translator 1 in 1 shaders unsupported operation\n'
        self.assertFalse(run(full_log().replace('library stamp:', warning + 'library stamp:'))['summary_checks_passed'])

    def test_information_only_translator_note_is_risk(self):
        note = '  translator 1 in 1 shaders resolved handle through phi\n'
        result = run(full_log().replace('library stamp:', note + 'library stamp:'))
        self.assertTrue(result['summary_checks_passed'])
        self.assertTrue(any('translator reported notes' in x for x in result['risks']))

    def test_translator_summary_at_upstream_limit_fails_closed(self):
        entries = ''.join(f'  translator 1 in 1 shaders informational note {i}\n' for i in range(12))
        result = run(full_log().replace('library stamp:', entries + 'library stamp:'))
        self.assertFalse(result['summary_checks_passed'])
        self.assertTrue(any('may be truncated' in x for x in result['errors']))

    def test_incomplete_query_or_translator_record_fails_closed(self):
        for line in ('  queries without an answer 12\n', '  translator 3 in\n'):
            result = run(full_log().replace('library stamp:', line + 'library stamp:'))
            self.assertFalse(result['summary_checks_passed'])

    def test_base_shader_failure_and_inconsistent_summary(self):
        for line in ('shaders 2: ok 1, translation failed 1', 'shaders 2: ok 3, '):
            with self.subTest(line=line):
                self.assertFalse(run(full_log().replace('shaders 2: ok 2,', line))['summary_checks_passed'])

    def test_variant_compile_failure_and_cache_failure(self):
        base = full_log()
        cases = [base.replace('0 failed to compile', '1 failed to compile', 1),
                 base.replace('rebuilt 1, compiled 1', 'rebuilt 1, compiled 0'),
                 base.replace('mesh libraries (<vertex>_<geometry>_m3, dmsh_mesh.py): none',
                              'mesh libraries (<vertex>_<geometry>_m3, dmsh_mesh.py): failed to compile 1')]
        for log in cases:
            with self.subTest(log=log):
                self.assertFalse(run(log)['summary_checks_passed'])

    def test_missing_variant_is_unverified_risk(self):
        result = run(full_log().replace('0 not generated;', '1 not generated;', 1))
        self.assertTrue(result['summary_checks_passed'])
        self.assertTrue(any('not generated' in x for x in result['risks']))

    def test_undecoded_binding_and_unfillable_reads_fail(self):
        for log in (full_log().replace('slot was not decoded 0', 'slot was not decoded 1'),
                    full_log().replace('replay layer cannot fill 0', 'replay layer cannot fill 2')):
            self.assertFalse(run(log)['summary_checks_passed'])

    def test_truncation_missing_or_wrong_stamp_and_reordered_records_fail(self):
        base = full_log()
        for log in (base[:base.index('library stamp:')],
                    base.replace('0100C2500FC20000', '0100000000000000'),
                    base.replace('c1_full.tsv: not proven bounded: 0 shaders\n', ''),
                    base.replace('cb_extent.tsv:', 'broken.tsv:'),
                    base.replace('library stamp: game 0100C2500FC20000, inputs 0123456789ab\n', '') +
                    'library stamp: game 0100C2500FC20000, inputs 0123456789ab\n'):
            self.assertFalse(run(log)['summary_checks_passed'])

    def test_stale_duplicate_and_partial_summaries_fail(self):
        base = full_log()
        for log in (base + 'shaders 2: ok 2, \n', base + 'no library stamp: partial\n',
                    base.replace('variant cache:', 'partial cache:')):
            self.assertFalse(run(log)['summary_checks_passed'])

    def test_supervisor_failure_or_missing_exit_fails(self):
        for sup in (supervisor(1), 'Shader build started; monitored process 12\n',
                    supervisor() + 'Stopping shader build: disk reserve reached\n',
                    supervisor() + supervisor()):
            self.assertFalse(run(full_log(), sup)['summary_checks_passed'])

    def test_red_compiler_error_and_traceback_fail_without_leaking(self):
        for bad in ('[RED] secret-key\n', '  [RED] secret-key\n', '/private/secret-file.metal:1: error: bad\n',
                    'Traceback (most recent call last):\n'):
            result = run(bad + full_log())
            self.assertFalse(result['summary_checks_passed'])
            self.assertNotIn('secret-', json.dumps(result))

    def test_cli_fails_closed_for_unreadable_log_without_printing_path(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = io.StringIO()
            with contextlib.redirect_stderr(capture):
                code = audit.main(['--build-log', str(Path(directory) / 'secret-file'),
                                   '--supervisor-log', str(Path(directory) / 'also-missing')])
            self.assertEqual(code, 1)
            self.assertNotIn('secret-file', capture.getvalue())


if __name__ == '__main__':
    unittest.main()
