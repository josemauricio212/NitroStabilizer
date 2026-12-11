import csv
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from session_report import generate, rate


class SessionTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.log = self.directory / 'session.csv'
        self.frames = self.directory / 'frames.csv'
        columns = ['timestamp', 'available_mib', 'alerts', 'gpu_pct', 'game']
        with self.log.open('w', encoding='utf-8', newline='') as file:
            writer = csv.writer(file)
            writer.writerow(columns)
            writer.writerow(['2026-12-11T12:00:00', 512, 'RAM;RAM', 10, '<Game>&.exe'])
            writer.writerow(['2026-12-11T12:00:03', 450, 'RAM;VRAM', 96, '<Game>&.exe'])
            writer.writerow(['2026-12-11T12:00:06', 480, 'RAM', '', '<Game>&.exe'])
        with self.frames.open('w', encoding='utf-8', newline='') as file:
            writer = csv.writer(file)
            writer.writerow(['Application', 'MsBetweenPresents'])
            writer.writerows([['<Game>&.exe', 16]] * 195 + [['<Game>&.exe', 60]] * 5)

    def test_report_without_frame_capture(self):
        generated = generate(self.log)
        result = generated.read_text(encoding='utf-8')
        self.assertIn('Não medido. Anexe uma captura', result)
        self.assertIn('3/3 amostras', result)
        self.assertIn('2/3 amostras', result)
        self.assertIn('0/3 amostras', result)
        self.assertIn('<svg', result)
        self.assertIn('&lt;Game&gt;&amp;.exe', result)
        self.assertNotIn('<Game>', result)

    def test_report_from_cli_with_presentmon(self):
        output = self.directory / 'with_frames.html'
        subprocess.run([sys.executable, '-m', 'session_report', str(self.log),
                        '--presentmon', str(self.frames), '--output', str(output)], check=True,
                       capture_output=True)
        self.assertIn('200 quadros', output.read_text(encoding='utf-8'))
        self.assertIn('60.0 ms', output.read_text(encoding='utf-8'))

    def test_reject_wrong_source_and_output(self):
        with self.assertRaisesRegex(ValueError, 'CSV de sessão'):
            generate(self.frames)
        with self.assertRaises(ValueError):
            generate(self.log, output=self.log)
        with self.assertRaisesRegex(ValueError, 'Nenhum quadro'):
            generate(self.log, frames=self.frames, process='outro.exe')

    def test_throughput_missing_and_reset(self):
        self.assertEqual(rate((1, 0), (1 + 2 * 1024**2, 4 * 1024**2), 2), (1, 2))
        self.assertEqual(rate((10, 10), (0, 100), 2), (None, None))
        self.assertEqual(rate(None, (10, 10), 0), (None, None))


if __name__ == '__main__':
    unittest.main()
