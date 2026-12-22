import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from screen_logic import (MediaLibrary, neighbours, direction_to, route, ease,
                          slide_positions, validate_screens, numbered_file,
                          load_display, save_display, DEFAULT_DISPLAY)
from protocol import parse_line, EventGate, REALMS


class ScreenLogicTests(unittest.TestCase):
    def test_neighbours_wrap(self):
        self.assertEqual(neighbours(1), (12, 1, 2))
        self.assertEqual(neighbours(12), (11, 12, 1))

    def test_all_routes_terminate_without_jumps(self):
        for start in range(1, 13):
            for end in range(1, 13):
                path = route(start, end)
                self.assertLessEqual(len(path), 6)
                prev = start
                for n in path:
                    self.assertIn((n - prev) % 12, (1, 11))
                    prev = n
                self.assertEqual(prev, end)

    def test_boundary_and_reverse_direction(self):
        self.assertEqual(direction_to(12, 1), 1)
        self.assertEqual(direction_to(1, 12), -1)
        self.assertEqual(direction_to(2, 1), -1)
        self.assertEqual(route(1, 4), [2, 3, 4])

    def test_bad_sector_rejected(self):
        for bad in (0, 13, True, '1', 1.1):
            with self.assertRaises(ValueError):
                neighbours(bad)

    def test_translation_is_contiguous_across_panel_boundaries(self):
        for d in (1, -1):
            for p in (0, .01, .25, .5, .99, 1):
                xs = slide_positions(d, p, 1920)
                for a, b in zip(xs, xs[1:]):
                    self.assertAlmostEqual(b - a, 1920)
                self.assertEqual(len(xs), 4)
        self.assertEqual(slide_positions(1, 1, 1920), [-1920, 0, 1920, 3840])
        self.assertEqual(slide_positions(-1, 1, 1920), [0, 1920, 3840, 5760])

    def test_ease_continuous_monotone_endpoints(self):
        values = [ease(i / 100) for i in range(101)]
        self.assertEqual(values[0], 0)
        self.assertEqual(values[-1], 1)
        self.assertEqual(values, sorted(values))
        self.assertEqual(ease(.5), .5)

    def test_three_unique_extend_surfaces_required(self):
        surfaces = [(-1920, 0, 1920, 1080), (0, 0, 1920, 1080), (1920, 0, 1920, 1080)]
        validate_screens([2, 0, 1], surfaces)
        for indices in ([0, 0, 1], [-1, 0, 1], [0, 1, 3], [0, 1]):
            with self.assertRaises(ValueError):
                validate_screens(indices, surfaces)
        with self.assertRaises(ValueError):
            validate_screens([0, 1, 2], [surfaces[0], surfaces[0], surfaces[2]])

    def test_old_video_config_still_works_and_defaults_to_24_stills(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'media_config.json').write_text('{"1":"media/01.mp4"}', encoding='utf-8')
            lib = MediaLibrary(root)
            self.assertEqual(len(lib.items), 12)
            self.assertEqual(lib.items[1].video, root / 'media/01.mp4')
            self.assertEqual(lib.items[12].last, root / 'stills/last/12.png')
            self.assertEqual(len(lib.missing()), 36)

    def test_custom_unicode_paths_saved_without_changing_media_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'media_config.json').write_text('{}', encoding='utf-8')
            lib = MediaLibrary(root)
            (root / '我的 首帧.png').write_bytes(b'original-media')
            lib.items[1].first = root / '我的 首帧.png'
            lib.save()
            reread = MediaLibrary(root)
            self.assertEqual(reread.items[1].first, lib.items[1].first)
            self.assertEqual((root / '我的 首帧.png').read_bytes(), b'original-media')

    def test_malformed_config_does_not_get_silently_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'media_config.json').write_text('[]', encoding='utf-8')
            with self.assertRaises(ValueError):
                MediaLibrary(root)
            self.assertEqual((root / 'media_config.json').read_text(), '[]')

    def test_bulk_import_rejects_ambiguous_numbering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '01_first.PNG').touch()
            self.assertEqual(numbered_file(root, 1, 'first').name, '01_first.PNG')
            self.assertIsNone(numbered_file(root, 2, 'first'))
            (root / '1.jpg').touch()
            with self.assertRaises(ValueError):
                numbered_file(root, 1, 'first')

    def test_display_options_roundtrip_and_reject_bad_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = dict(DEFAULT_DISPLAY, transition_ms=900, canvas_height=720, loop_video=True)
            save_display(tmp, settings)
            self.assertEqual(load_display(tmp), settings)
            save_display(tmp, dict(settings, transition_ms=-1))
            with self.assertRaises(ValueError):
                load_display(tmp)

    def test_protocol_gate_keeps_replay_and_mapping_checks(self):
        gate = EventGate()
        for n in range(1, 13):
            raw = json.dumps(dict(v=2, boot=123, seq=n, event='SELECT', outer=n, media=n, realm=REALMS[n-1])).encode()
            event = parse_line(raw)
            self.assertIsNotNone(event)
            self.assertTrue(gate.accept(event))
            self.assertFalse(gate.accept(event))
        self.assertIsNone(parse_line(b'{"v":2,"boot":123,"seq":13,"event":"SELECT","outer":1,"media":1,"realm":"A"}'))


if __name__ == '__main__':
    unittest.main()
