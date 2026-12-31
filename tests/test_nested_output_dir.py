import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)


class NestedOutputDirTests(unittest.TestCase):
    """A corpus with its own command needs test/output just as a mode does."""

    def setUp(self):
        registry = patch.dict(regtest.Corpus.all_corpora, clear=True)
        registry.start()
        self.addCleanup(registry.stop)

        flat = patch.object(regtest.Corpus, 'flat', False)
        flat.start()
        self.addCleanup(flat.stop)

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp.name)

        os.mkdir('test')
        Path('test/corpus-input.txt').write_text('one\ntwo\n', encoding='utf-8')
        Path('test/tests.json').write_text(json.dumps({
            'settings': {'structure': 'nested'},
            'corpus': {'command': 'cat', 'input': 'corpus-input.txt'},
        }), encoding='utf-8')

    def test_run_creates_the_output_directory(self):
        corpus = regtest.Corpus('corpus', {'command': 'cat',
                                           'input': 'corpus-input.txt'})
        self.assertFalse(os.path.isdir('test/output'))

        corpus.run()

        self.assertTrue(os.path.isdir('test/output'))
        self.assertTrue(os.path.isfile('test/output/corpus-all.txt'))
        self.assertIn('one', Path('test/output/corpus-all.txt').read_text(encoding='utf-8'))
