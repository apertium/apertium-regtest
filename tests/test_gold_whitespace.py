import importlib.util
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)


def make_corpus(name, output, expect, gold=None):
    """One corpus, one input, one relevant step."""
    corpus = regtest.Corpus(name, {'command': 'unused', 'input': None})
    corpus.loaded = True
    corpus.hashes = ['h1']
    corpus.data = {
        'inputs': {'h1': [0, 'h1']},
        'cmds': [{
            'cmd': 'final', 'opt': 'final', 'relevant': True,
            'output': {'h1': [0, output]},
            'expect': {'h1': [0, expect]},
            'gold': dict(gold or {}),
            'trace': {},
        }],
        'count': 1, 'add': [], 'del': [],
    }
    return corpus


class GoldWhitespaceTests(unittest.TestCase):
    def setUp(self):
        registry = patch.dict(regtest.Corpus.all_corpora, clear=True)
        registry.start()
        self.addCleanup(registry.stop)

    def test_accepting_an_output_that_ends_in_a_space_sticks(self):
        # Apertium keeps the input's blanks, so an output can end with one.
        output = '^The/The<det>$ '
        corpus = regtest.Corpus.all_corpora['c'] = make_corpus('c', output, '^The/The<prn>$ ')
        self.assertEqual(corpus.change_bucket('h1'), 'changed_final')

        with tempfile.TemporaryDirectory() as directory:
            name = os.path.join(directory, 'gold.txt')
            with patch.object(regtest.Corpus, 'gold_name', lambda self, cmd: name):
                corpus.set_gold('h1', [output])
                # What the next run of the tests reads back.
                corpus.data['cmds'][0]['gold'] = regtest.load_gold(name)

        self.assertNotEqual(corpus.change_bucket('h1'), 'changed_final')

    def test_accepting_an_output_that_begins_with_a_space_sticks(self):
        output = ' ^x/x<n>$'
        corpus = regtest.Corpus.all_corpora['c'] = make_corpus('c', output, ' ^x/x<vblex>$')
        with tempfile.TemporaryDirectory() as directory:
            name = os.path.join(directory, 'gold.txt')
            with patch.object(regtest.Corpus, 'gold_name', lambda self, cmd: name):
                corpus.set_gold('h1', [output])
                corpus.data['cmds'][0]['gold'] = regtest.load_gold(name)

        self.assertNotEqual(corpus.change_bucket('h1'), 'changed_final')
        self.assertEqual(corpus.get_changed_hashes(), [])

    def test_an_output_that_differs_inside_is_still_a_changed_result(self):
        corpus = regtest.Corpus.all_corpora['c'] = make_corpus(
            'c', '^x/x<n>$', '^x/x<vblex>$', {'h1': ['^y/y<n>$']})
        self.assertEqual(corpus.change_bucket('h1'), 'changed_final')

    def test_a_file_in_the_old_shape_still_reads_the_same(self):
        with tempfile.TemporaryDirectory() as directory:
            name = os.path.join(directory, 'gold.txt')
            with open(name, 'w') as gold:
                gold.write('[h1]\n^a/a<n>$ [/option]\n^a/a<vblex>$ [/option]\n[/h1]\n')
            self.assertEqual(regtest.load_gold(name), {'h1': ['^a/a<n>$', '^a/a<vblex>$']})


if __name__ == '__main__':
    unittest.main()
