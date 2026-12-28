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


def make_corpus(name, rows, gold=None, additions=(), deletions=()):
    corpus = regtest.Corpus(name, {'command': 'unused', 'input': None})
    corpus.loaded = True
    corpus.hashes = list(rows)
    inputs = {h: [i, h] for i, h in enumerate(rows)}
    cmds = []
    for index, step in enumerate(('intermediate', 'final')):
        cmds.append({
            'cmd': step,
            'opt': step,
            'relevant': index == 1,
            'output': {h: [i, values[index]] for i, (h, values) in enumerate(rows.items())},
            'expect': {h: [i, 'expected'] for i, h in enumerate(rows) if h not in additions},
            'gold': (gold or {}) if index == 1 else {},
            'trace': {},
        })
    corpus.data = {
        'inputs': inputs, 'cmds': cmds, 'count': len(rows),
        'add': list(additions), 'del': list(deletions),
    }
    return corpus


class PaginationTests(unittest.TestCase):
    def setUp(self):
        registry = patch.dict(regtest.Corpus.all_corpora, clear=True)
        registry.start()
        self.addCleanup(registry.stop)

    def test_changed_results_prioritized_before_pagination(self):
        make_corpus('test', {
            'unchanged': ('expected', 'expected'),
            'intermediate': ('changed', 'expected'),
            'accepted': ('expected', 'accepted value'),
            'final': ('expected', 'changed'),
        }, gold={'accepted': ['accepted value']})
        pages = [regtest.cb_load(page, step=1)['state'] for page in range(4)]
        self.assertEqual([list(page['test']['inputs']) for page in pages],
                         [['final'], ['intermediate'], ['accepted'], ['unchanged']])
        self.assertTrue(all(page['_count'] == 4 and page['_pages'] == 4 for page in pages))

    def test_priority_across_corpora_and_unique_hashes(self):
        make_corpus('A', {'same': ('expected', 'expected'), 'a': ('changed', 'expected')})
        make_corpus('B', {'same': ('expected', 'changed'), 'b': ('expected', 'expected')})
        first = regtest.cb_load(0, step=2)['state']
        second = regtest.cb_load(1, step=2)['state']
        self.assertEqual(list(first['A']['inputs']), ['a'])
        self.assertEqual(list(first['B']['inputs']), ['same'])
        self.assertEqual(list(second['A']['inputs']), ['same'])
        self.assertEqual(list(second['B']['inputs']), ['b'])
        self.assertEqual(first['_count'], 4)
        self.assertEqual(first['_pages'], 2)

    def test_loads_real_corpus_files_before_ordering(self):
        previous_directory = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                Path('test').mkdir()
                Path('test/input.txt').write_text('unchanged\nchanged\n')
                unchanged = regtest.hash_line('unchanged')
                changed = regtest.hash_line('changed')
                regtest.Corpus('sample', {'command': 'unused', 'input': 'input.txt'})
                regtest.save_output('test/sample-all-expected.txt', {
                    unchanged: [0, 'same'], changed: [1, 'old'],
                })
                regtest.save_output('test/sample-all-output.txt', {
                    unchanged: [0, 'same'], changed: [1, 'new'],
                })
                page = regtest.cb_load(0, step=1)['state']
                self.assertEqual(list(page['sample']['inputs']), [changed])
                self.assertEqual(page['_pages'], 2)
            finally:
                os.chdir(previous_directory)

    def test_added_and_deleted_metadata_preserved(self):
        make_corpus('test', {'new': ('new', 'new'), 'changed': ('expected', 'new')},
                    additions=('new',), deletions=('deleted',))
        first = regtest.cb_load(0, step=1)['state']
        second = regtest.cb_load(1, step=1)['state']
        self.assertEqual(list(first['test']['inputs']), ['changed'])
        self.assertEqual(list(second['test']['inputs']), ['new'])
        for page in (first, second):
            self.assertEqual(page['test']['add'], ['new'])
            self.assertEqual(page['test']['del'], ['deleted'])
            self.assertEqual(page['_count'], 2)


if __name__ == '__main__':
    unittest.main()
