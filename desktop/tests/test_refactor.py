"""Regression checks for shared playback and configuration after refactoring."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from three_screen import Output
from screen_logic import numbered_file

APP = QApplication.instance() or QApplication([])
DESKTOP = Path(__file__).resolve().parents[1]


class RefactorTests(unittest.TestCase):
    def test_offline_import_does_not_load_hardware_control(self):
        result = subprocess.run([sys.executable, '-c',
            "import sys; import simulator; assert 'player' not in sys.modules; "
            "assert 'serial' not in sys.modules"], cwd=DESKTOP, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_player_output_import_remains_compatible(self):
        from player import Output as LegacyOutput
        self.assertIs(LegacyOutput, Output)

    def test_preview_mapping_follows_updated_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'media_config.json').write_text('{}', encoding='utf-8')
            output = Output(root)
            try:
                self.assertFalse(output.config_error)
                for n in range(1, 13):
                    self.assertEqual(output.media[n], root / 'media' / f'{n:02}.mp4')
                output.engine.media.items[1].video = root / 'custom.mp4'
                self.assertEqual(output.media[1], root / 'custom.mp4')
                output.engine._start_video = lambda: None
                output.play(output.media[1], 1)
                self.assertEqual(output.engine.requested, 1)
                output.engine.phase_start -= 1.6
                output.engine.tick()
                self.assertEqual(output.engine.current, 1)
            finally:
                output.shutdown()

    def test_bad_video_config_does_not_enable_default_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'media_config.json').write_text('[]', encoding='utf-8')
            output = Output(tmp)
            try:
                self.assertTrue(output.config_error)
                self.assertEqual(output.media, {})
            finally:
                output.shutdown()

    def test_bad_stills_keep_custom_video_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'media_config.json').write_text(json.dumps({'1': 'custom.mp4'}))
            (root / 'stills_config.json').write_text('[]')
            output = Output(root)
            try:
                self.assertTrue(output.config_error)
                self.assertEqual(output.media[1], root / 'custom.mp4')
            finally:
                output.shutdown()

    def test_prelisted_folder_keeps_ambiguity_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '01_first.png').touch()
            files = tuple(root.iterdir())
            with patch.object(Path, 'iterdir', side_effect=AssertionError('rescanned')):
                self.assertEqual(numbered_file(root, 1, 'first', files=files), files[0])
                self.assertIsNone(numbered_file(root, 2, 'first', files=files))
            (root / '1.jpg').touch()
            with self.assertRaises(ValueError):
                numbered_file(root, 1, 'first', files=tuple(root.iterdir()))


if __name__ == '__main__':
    unittest.main()
