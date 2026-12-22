"""Qt pixel/state and decoder tests; also run on Windows without connected screens."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

if importlib.util.find_spec('PySide6') is None:
    raise unittest.SkipTest('Qt测试需要PySide6；请在用户电脑运行04_Run_Desktop_Tests.bat')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer
from screen_logic import MediaLibrary, DEFAULT_DISPLAY
from three_screen import StripEngine, StripView, MediaDialog, ScreenDialog, Outputs

APP = QApplication.instance() or QApplication([])


class Clock:
    value = 0.0

    def __call__(self):
        return self.value


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = MediaLibrary.defaults(self.tmp.name)
        self.clock = Clock()
        self.engine = StripEngine(self.lib, DEFAULT_DISPLAY, clock=self.clock)
        self.engine.timer.stop()
        self.engine.width, self.engine.height = 160, 90
        for n in range(1, 13):
            for kind in ('first', 'last'):
                p = getattr(self.lib.items[n], kind)
                p.parent.mkdir(parents=True, exist_ok=True)
                image = QImage(160, 90, QImage.Format.Format_RGB32)
                image.fill(QColor((n * 17) % 256, 20 if kind == 'first' else 220, (n * 7) % 256))
                self.assertTrue(image.save(str(p)))
        self.started = []
        self.engine._start_video = lambda: self.started.append(self.engine.current)

    def tearDown(self):
        self.engine.shutdown()
        self.tmp.cleanup()

    def advance(self, seconds):
        self.clock.value += seconds
        self.engine.tick()

    def colour(self, slot):
        return self.engine.canvas.pixelColor(slot * 160 + 80, 45)

    def test_static_roles_and_wrap(self):
        self.engine.select(1)
        self.advance(1.51)
        self.assertEqual(self.colour(0), self.engine.still(12, 'last').pixelColor(80, 45))
        self.assertEqual(self.colour(1), self.engine.still(1, 'first').pixelColor(80, 45))
        self.assertEqual(self.colour(2), self.engine.still(2, 'first').pixelColor(80, 45))

    def test_crossfade_midpoint_and_playback_order(self):
        self.engine.select(1)
        self.advance(1.51)
        old = [self.colour(i) for i in range(3)]
        self.engine.select(8)
        self.advance(.75)
        for i, card in enumerate(self.engine.desired_cards(8)):
            new = card.pixelColor(80, 45)
            for x in (0, 80, 159):
                actual = self.engine.canvas.pixelColor(i*160+x, 45)
                for a, b, v in zip(old[i].getRgb(), new.getRgb(), actual.getRgb()):
                    self.assertAlmostEqual(v, (a+b)/2, delta=2)
        self.assertEqual(self.started, [1])
        self.advance(.76)
        self.assertEqual(self.started, [1, 8])

    def test_reverse_wrap(self):
        self.engine.select(1)
        self.advance(1.51)
        self.engine.select(12)
        self.advance(1.51)
        self.assertEqual(self.engine.current, 12)
        self.assertEqual(self.colour(0), self.engine.still(11, 'last').pixelColor(80, 45))
        self.assertEqual(self.colour(2), self.engine.still(1, 'first').pixelColor(80, 45))

    def test_latest_selection_does_not_reset_animation_and_skips_stale_requests(self):
        self.engine.select(1)
        self.advance(1.51)
        self.engine.select(2)
        self.advance(.2)
        before = self.engine.canvas.copy()
        self.engine.select(3)
        self.engine.select(4)
        self.assertEqual(before, self.engine.canvas)
        self.advance(1.51)
        self.advance(1.51)
        self.assertEqual(self.engine.current, 4)
        self.assertEqual(self.started, [1, 4])

    def test_repeat_does_not_restart_and_fault_cancels_pending(self):
        self.engine.select(1)
        self.advance(1.51)
        self.engine.select(1)
        self.advance(1.51)
        self.assertEqual(self.started, [1])
        self.engine.select(2)
        self.engine.select(4)
        self.engine.message('装置故障')
        self.advance(20)
        self.assertIsNone(self.engine.current)
        self.assertIsNone(self.engine.requested)
        self.assertEqual(self.engine.phase, 'empty')
        self.assertEqual(self.started, [1])

    def test_three_output_crops_reconstruct_identical_canvas(self):
        self.engine.select(1)
        self.advance(1.51)
        self.engine.select(2)
        self.advance(.3)
        outputs = [StripView(self.engine, i) for i in range(3)]
        for i, view in enumerate(outputs):
            view.setMinimumSize(1, 1)
            view.resize(160, 90)
            actual = view.grab().toImage()
            expected = self.engine.canvas.copy(i * 160, 0, 160, 90)
            for x in (0, 40, 80, 120, 159):
                self.assertEqual(actual.pixelColor(x, 45), expected.pixelColor(x, 45))
            view.deleteLater()

    def test_media_and_screen_dialogs_construct_without_hardware(self):
        dialog = MediaDialog(self.lib)
        self.assertEqual(dialog.table.rowCount(), 12)
        self.assertIn('视频', dialog.report.text())
        dialog.reject()
        screen = ScreenDialog(DEFAULT_DISPLAY, Path(self.tmp.name))
        self.assertEqual(len(screen.combos), 3)
        screen.reject()


class DecoderTest(unittest.TestCase):
    def test_actual_video_decodes_and_holds_custom_tail(self):
        fixture = Path(__file__).parent / 'fixtures' / 'test_clip.mp4'
        self.assertTrue(fixture.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            lib = MediaLibrary.defaults(tmp)
            lib.items[1].video = fixture
            for path in (lib.items[1].first, lib.items[1].last):
                path.parent.mkdir(parents=True, exist_ok=True)
                image = QImage(160, 90, QImage.Format.Format_RGB32)
                image.fill(QColor('blue' if path == lib.items[1].last else 'red'))
                image.save(str(path))
            engine = StripEngine(lib, DEFAULT_DISPLAY)
            received = []
            loop = QEventLoop()
            engine.changed.connect(lambda: received.append(engine.received_frame))
            engine.select(1)
            QTimer.singleShot(7000, loop.quit)
            loop.exec()
            self.assertIn(True, received, 'Qt没有解码出视频画面')
            self.assertFalse(engine.accept_video)
            color = engine.canvas.pixelColor(engine.width + engine.width // 2, engine.height // 2)
            self.assertGreater(color.blue(), 240)
            self.assertLess(color.red(), 20)
            engine.shutdown()


if __name__ == '__main__':
    unittest.main()
