"""Regressão da cardinalidade e integridade do laboratório sintético."""
import unittest
from unittest.mock import patch

import scenario_lab


class ScenarioLabTests(unittest.TestCase):
    def test_weighted_grid_and_probes(self):
        report = scenario_lab.run()
        self.assertEqual(report["sinteticos_modelados"], 2_000_000_000)
        self.assertEqual(report["classes_ponderadas"], 192)
        self.assertEqual(report["cenarios_distintos_executados_na_grade"], 41_216)
        self.assertEqual(report["sondas_adicionais_fora_da_grade"], 24)
        self.assertEqual(report["com_hipotese"], 833_870_400)
        self.assertEqual(report["sem_hipotese"], 1_166_129_600)
        self.assertEqual(
            report["combinacoes_por_hipotese_com_sobreposicao"],
            {
                "disk": 500_000_000,
                "thermal": 300_000_000,
                "vram": 200_000_000,
                "ram": 300_000_000,
                "gpu": 60_000_000,
                "cpu": 92_400_000,
            },
        )

    def test_incorrect_classifier_fails_the_campaign(self):
        with patch.object(scenario_lab, "classify", return_value=()):
            with self.assertRaisesRegex(AssertionError, "esperado"):
                scenario_lab.run()


if __name__ == "__main__":
    unittest.main()
