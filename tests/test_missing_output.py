import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)


def make_corpus(name, rows, missing=(), relevant_steps=('final',), additions=()):
    """Build a loaded corpus whose steps lack an output for the hashes in missing."""
    corpus = regtest.Corpus(name, {'command': 'unused', 'input': None})
    corpus.loaded = True
    corpus.hashes = list(rows)
    inputs = {h: [i, h] for i, h in enumerate(rows)}
    cmds = []
    for step in ('intermediate', 'final'):
        cmds.append({
            'cmd': step,
            'opt': step,
            'relevant': step in relevant_steps,
            'output': {h: [i, 'expected'] for i, h in enumerate(rows)
                       if h not in missing},
            'expect': {h: [i, 'expected'] for i, h in enumerate(rows)
                       if h not in additions},
            'gold': {},
            'trace': {},
        })
    corpus.data = {
        'inputs': inputs, 'cmds': cmds, 'count': len(rows),
        'add': list(additions), 'del': [],
    }
    corpus.commands = {'intermediate': 0, 'final': 1}
    corpus.relevant_commands = list(relevant_steps)
    return corpus


class MissingOutputTests(unittest.TestCase):
    """A step can stop producing a line that the expected file still holds."""

    def setUp(self):
        registry = patch.dict(regtest.Corpus.all_corpora, clear=True)
        registry.start()
        self.addCleanup(registry.stop)

    def test_changed_hashes_report_a_missing_output(self):
        corpus = make_corpus('test', ['kept', 'vanished'], missing=['vanished'])
        self.assertEqual(corpus.get_changed_hashes(), ['vanished'])

    def test_cli_moves_to_next_corpus_after_skipping_a_missing_output(self):
        make_corpus('alpha', ['one'], missing=['one'])
        make_corpus('beta', ['two'], missing=['two'])
        with patch.dict(regtest.RegtestShell.lines_todo, clear=True), patch('builtins.print'):
            shell = regtest.RegtestShell()
            self.assertEqual((shell.current_corpus, shell.current_hash), ('alpha', 'one'))
            shell.do_skip('')
            self.assertEqual((shell.current_corpus, shell.current_hash), ('beta', 'two'))
            shell.do_skip('')
            self.assertIsNone(shell.current_hash)

    def test_bucket_of_a_missing_output(self):
        corpus = make_corpus('test', ['kept', 'vanished'], missing=['vanished'])
        self.assertEqual(corpus.change_bucket('vanished'), 'changed_final')
        self.assertEqual(corpus.change_bucket('kept'), 'unchanged')

    def test_bucket_of_a_missing_output_of_an_earlier_step(self):
        corpus = make_corpus('test', ['kept', 'vanished'], missing=['vanished'],
                             relevant_steps=())
        self.assertEqual(corpus.change_bucket('vanished'), 'changed_any')

    def test_accepting_a_missing_output_drops_the_expected_line(self):
        corpus = make_corpus('test', ['kept', 'vanished'], missing=['vanished'])
        with patch.object(regtest.Corpus, 'save'):
            changes = corpus.accept(['vanished'])

        self.assertEqual(changes, ['vanished'])
        for blob in corpus.data['cmds']:
            self.assertNotIn('vanished', blob['expect'])
            self.assertIn('kept', blob['expect'])

    def test_accepting_every_line_with_one_output_missing(self):
        corpus = make_corpus('test', ['kept', 'vanished'], missing=['vanished'])
        with patch.object(regtest.Corpus, 'save'):
            changes = corpus.accept()

        self.assertEqual(changes, ['vanished'])

    def test_added_line_without_an_output_is_left_pending(self):
        corpus = make_corpus('test', ['kept', 'added'], missing=['added'],
                             additions=['added'])
        with patch.object(regtest.Corpus, 'save'):
            changes = corpus.accept_add_del()

        self.assertEqual(changes, [])
        for blob in corpus.data['cmds']:
            self.assertNotIn('added', blob['expect'])
