import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        old_directory = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, old_directory)
        Path('test').mkdir()
        Path('test/input.txt').write_text('first\nsecond\n', encoding='utf-8')
        Path('identity.py').write_text(
            'import sys\nsys.stdout.buffer.write(sys.stdin.buffer.read())\n',
            encoding='utf-8',
        )
        for registry in (regtest.Corpus.all_corpora, regtest.Mode.all_modes):
            registry_patch = patch.dict(registry, clear=True)
            registry_patch.start()
            self.addCleanup(registry_patch.stop)
        mode = ET.Element('mode', {'name': 'test-mode'})
        pipeline = ET.SubElement(mode, 'pipeline')
        for name in ('first', 'final'):
            ET.SubElement(pipeline, 'program', {
                'name': shlex.quote(sys.executable) + ' identity.py',
                'debug-suff': name,
            })
        regtest.Mode(mode)

    def test_mode_stream_preferences_for_every_input_and_step(self):
        corp = regtest.Corpus('preferred', {
            'mode': 'test-mode', 'input': 'input.txt', 'setvar': 'me_vi,infa_infe',
        })
        corp.run()
        marker = b'[<STREAMCMD:SETVAR:me_vi,infa_infe>]'
        for name in ('first', 'final'):
            output = Path(corp.out_name(name)).read_bytes()
            self.assertEqual(output.count(marker), 2)
            segments = output.split(b'\0')
            self.assertTrue(all(part.startswith(marker) for part in segments[:-1]))
            self.assertEqual(segments[-1], b'')
            # Preference metadata must not alter the input hashes or parsed forms.
            self.assertEqual(regtest.load_output(corp.out_name(name)),
                             regtest.load_input('test/input.txt'))

    def test_no_preferences_unchanged_after_preferred_corpus(self):
        preferred = regtest.Corpus('preferred', {
            'mode': 'test-mode', 'input': 'input.txt', 'setvar': 'me_vi',
        })
        plain = regtest.Corpus('plain', {'mode': 'test-mode', 'input': 'input.txt'})
        preferred.run()
        self.assertIn(b'[<STREAMCMD:SETVAR:me_vi>]',
                      Path(preferred.out_name('final')).read_bytes())
        plain.run()
        self.assertEqual(Path(plain.out_name('final')).read_bytes(),
                         regtest.load_input_string('test/input.txt').encode('utf-8'))

    def test_custom_command_environment_isolated(self):
        Path('read_pref.py').write_text(
            'import os\nprint(os.environ.get("AP_SETVAR", "unset") or "empty")\n',
            encoding='utf-8',
        )
        command = shlex.quote(sys.executable) + ' read_pref.py'
        with patch.dict(os.environ, {'AP_SETVAR': 'inherited'}):
            for name, extra, expected in (
                ('preferred', {'setvar': 'me_vi'}, 'me_vi'),
                ('default', {}, 'inherited'),
                ('empty', {'setvar': ''}, 'empty'),
            ):
                corp = regtest.Corpus(name, {'command': command, 'input': None, **extra})
                corp.run()
                self.assertEqual(regtest.load_output(corp.out_name('all'))[regtest.hash_line('')][1],
                                 expected)
            self.assertEqual(os.environ['AP_SETVAR'], 'inherited')

    def test_static_cli_checks_two_preference_variants(self):
        # A synthetic pipeline step consumes the real stream marker and chooses
        # different output for each segment, like a preference-aware mode.
        Path('preferred.py').write_text(
            'import sys\n'
            'for segment in sys.stdin.read().split("\\0"):\n'
            '    if segment:\n'
            '        if "[<STREAMCMD:SETVAR:me_vi>]" in segment:\n'
            '            segment = segment.replace(" first", " preferred-first")\n'
            '            segment = segment.replace(" second", " preferred-second")\n'
            '        sys.stdout.write(segment + "\\0")\n',
            encoding='utf-8',
        )
        root = ET.Element('modes')
        mode = ET.SubElement(root, 'mode', {'name': 'variant'})
        pipeline = ET.SubElement(mode, 'pipeline')
        ET.SubElement(pipeline, 'program', {
            'name': shlex.quote(sys.executable) + ' preferred.py',
            'debug-suff': 'final',
        })
        ET.ElementTree(root).write('modes.xml', encoding='utf-8')
        Path('test/tests.json').write_text(json.dumps({
            'plain': {'mode': 'variant', 'input': 'input.txt'},
            'preferred': {'mode': 'variant', 'input': 'input.txt', 'setvar': 'me_vi'},
        }), encoding='utf-8')
        original = regtest.load_input('test/input.txt')
        regtest.save_output('test/plain-final-expected.txt', original)
        regtest.save_output('test/preferred-final-expected.txt', {
            hsh: [line, 'preferred-' + value] for hsh, (line, value) in original.items()
        })
        result = subprocess.run(
            [sys.executable, regtest.__file__, 'test'],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_invalid_setvar_reports_configuration_error(self):
        for invalid in ([], 12, None, 'bad>]', 'bad\nvalue', 'bad\0value'):
            with self.subTest(invalid=invalid):
                with self.assertRaises(SystemExit):
                    regtest.Corpus('invalid', {
                        'mode': 'test-mode', 'input': 'input.txt', 'setvar': invalid,
                    })


if __name__ == '__main__':
    unittest.main()
