import importlib.util
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)

HASH = 'AbCdEfGhIjKl'


class GoldRoundTripTests(unittest.TestCase):
    """What save_gold writes, load_gold has to read back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / 'gold.txt')

    def round_trip(self, options):
        regtest.save_gold(self.path, {HASH: options})
        return regtest.load_gold(self.path)

    def test_ordinary_option(self):
        self.assertEqual(self.round_trip(['^dog<n>$']), {HASH: ['^dog<n>$']})

    def test_several_options(self):
        back = self.round_trip(['^dog<n>$', '^cat<n>$'])
        self.assertEqual(sorted(back[HASH]), ['^cat<n>$', '^dog<n>$'])

    def test_empty_output_kept_as_gold(self):
        # A step can legitimately produce no output for a line; accepting that
        # as gold used to be dropped on the next load.
        self.assertEqual(self.round_trip(['']), {HASH: ['']})

    def test_whitespace_only_output_kept_as_gold(self):
        self.assertEqual(self.round_trip(['   ']), {HASH: ['']})

    def test_empty_option_beside_others(self):
        back = self.round_trip(['', '^dog<n>$'])
        self.assertEqual(sorted(back[HASH]), ['', '^dog<n>$'])

    def test_entry_without_any_option_is_still_an_error(self):
        Path(self.path).write_text('[%s]\n[/%s]\n' % (HASH, HASH), encoding='utf-8')
        self.assertEqual(regtest.load_gold(self.path), {})

    def test_empty_gold_matches_an_empty_output(self):
        back = self.round_trip([''])
        self.assertTrue(regtest.matches_gold('', back[HASH]))
        self.assertFalse(regtest.matches_gold('^dog<n>$', back[HASH]))
