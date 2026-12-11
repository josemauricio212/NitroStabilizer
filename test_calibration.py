import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from calibration import read_capture, compare, read_telemetry
from calibration_rules import classify


def capture(path, durations, game='re4.exe', extra=()):
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['Application', 'ProcessID', 'SwapChainAddress', 'MsBetweenPresents'])
        w.writerows([game, 1, '0x001', x] for x in durations)
        w.writerows(extra)


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = (Path(tmp.name) / name for name in ('a.csv', 'b.csv'))

    def test_metrics_and_real_cli(self):
        capture(self.a, [16] * 180 + [72] * 20)
        capture(self.b, [16] * 198 + [32] * 2)
        report = compare(read_capture(self.a), read_capture(self.b))
        self.assertEqual(report['before']['hitch_pct'], 10)
        self.assertEqual(report['after']['hitch_pct'], 0)
        self.assertEqual(report['delta_p99_ms'], -56)
        cmd = [sys.executable, '-m', 'calibration', str(self.a), str(self.b), '--process', 'RE4.EXE']
        result = subprocess.run(cmd, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)['game'], 're4.exe')

    def test_other_apps_and_ambiguous_chains(self):
        capture(self.a, [16] * 200, extra=[['steam.exe', 5, '0x001', 16]])
        with self.assertRaisesRegex(ValueError, 'vários aplicativos'):
            read_capture(self.a)
        self.assertEqual(len(read_capture(self.a, 're4.exe').frames), 200)
        capture(self.a, [16] * 200, extra=[['re4.exe', 1, '0x002', 20]] * 100)
        with self.assertRaisesRegex(ValueError, 'cadeias'):
            read_capture(self.a, 're4.exe')
        capture(self.a, [16] * 200, extra=[['re4.exe', 2, '0x001', 20]])
        with self.assertRaisesRegex(ValueError, 'sessões'):
            read_capture(self.a, 're4.exe')

    def test_holes_and_mismatch(self):
        capture(self.a, [16] * 4 + ['nan', 'inf', 0, -1])
        with self.assertRaisesRegex(ValueError, 'Captura curta'):
            read_capture(self.a)
        capture(self.a, [16] * 200)
        capture(self.b, [16] * 200, 'other.exe')
        with self.assertRaisesRegex(ValueError, 'mesmo executável'):
            compare(read_capture(self.a), read_capture(self.b))

    def test_telemetry_and_conservative_hypotheses(self):
        capture(self.a, [16] * 200)
        capture(self.b, [50] * 200)
        log = self.a.with_suffix('.log.csv')
        log.write_text('timestamp,available_mib,cpu_peak_pct,gpu_pct,vram_pct,gpu_temp_c\n'
                       + '2026-12-11T12:00:00,512,96,75,50,80\n' * 3, encoding='utf-8')
        sensors = read_telemetry(log, 8)
        self.assertEqual(sensors['ram_pct'], 93.75)
        report = compare(read_capture(self.a), read_capture(self.b), telemetry=sensors)
        self.assertEqual([item['id'] for item in report['suspects']], ['ram', 'cpu'])
        self.assertEqual(classify(cpu_pct=100, hitch_pct=100), ())
        self.assertEqual(classify(gpu_pct=100, hitch_pct=4.99), ())
        self.assertEqual(classify(gpu_pct=100, ram_pct=float('inf'), hitch_pct=5), ('gpu',))


if __name__ == '__main__':
    unittest.main()
