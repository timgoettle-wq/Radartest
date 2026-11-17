import unittest

from demo_scripte import temperaturreihe as tr


class TemperaturreiheTest(unittest.TestCase):

    def test_ladder_steps(self):
        self.assertEqual(tr.ladder_steps(2.0), [2.0, 1.5, 1.0, 0.5])
        self.assertEqual(tr.ladder_steps(6.0)[0], 6.0)
        self.assertEqual(tr.ladder_steps(6.0)[-1], 0.5)

    def test_next_ladder_top_starts_above_last_threshold(self):
        self.assertEqual(tr.next_ladder_top(None), 6.0)
        self.assertEqual(tr.next_ladder_top(1.5), 3.5)
        self.assertEqual(tr.next_ladder_top(5.0), 6.0)

    def test_threshold_from_results(self):
        results = [(3.0, False), (2.5, False), (2.0, True), (1.5, True)]
        self.assertEqual(tr.threshold_from_results(results), (2.5, 2.0))
        self.assertEqual(tr.threshold_from_results([(3.0, False)]), (3.0, None))
        self.assertEqual(tr.threshold_from_results([(3.0, True)]), (None, 3.0))

    def test_next_ladder_top_rounds_up_from_quarter(self):
        self.assertEqual(tr.next_ladder_top(3.25), 5.5)
        self.assertEqual(tr.next_ladder_top(2.75), 5.0)

    def test_refine_attset_only_between_neighbours(self):
        self.assertEqual(tr.refine_attset(2.5, 2.0), 2.25)
        self.assertIsNone(tr.refine_attset(None, 2.0))
        self.assertIsNone(tr.refine_attset(2.5, None))
        self.assertIsNone(tr.refine_attset(3.0, 2.0))

    def test_apply_refinement(self):
        self.assertEqual(tr.apply_refinement(2.5, 2.0, 2.25, 2, 2), (2.5, 2.25))
        self.assertEqual(tr.apply_refinement(2.5, 2.0, 2.25, 1, 2), (2.5, 2.25))
        self.assertEqual(tr.apply_refinement(2.5, 2.0, 2.25, 0, 2), (2.25, 2.0))
        self.assertEqual(tr.apply_refinement(2.5, 2.0, 2.25, 0, 0), (2.5, 2.0))
        self.assertEqual(tr.apply_refinement(2.5, 2.0, None, 0, 0), (2.5, 2.0))

    def test_temperature_is_stable(self):
        self.assertFalse(tr.temperature_is_stable([30.0, 34.0]))
        self.assertFalse(tr.temperature_is_stable([33.0, 35.0, 36.0]))
        self.assertTrue(tr.temperature_is_stable([30.0, 37.9, 38.0, 38.1]))
        self.assertFalse(tr.temperature_is_stable([37.9, None, 38.0]))

    def test_prepare_cooldown_sets_airgap_and_runs_precheck(self):
        class Controller:
            radest_temperature_c = 25.0
            def __init__(self):
                self.calls = []
            def _read_radest_temperature(self):
                pass
            def run_precheck(self, airgap_m):
                self.calls.append(airgap_m)
                return {"status": "completed", "airgap_m": airgap_m,
                        "polarization": "8,77.00", "frequency_range": "x",
                        "power": "y"}

        controller = Controller()
        reihe = tr.Temperaturreihe(controller, False)
        result = tr.prepare_cooldown(controller, reihe, 0.5)
        self.assertEqual(controller.calls, [0.5])
        self.assertEqual(result["airgap_m"], 0.5)
        self.assertEqual(reihe.temperature_rows[-1]["phase"], "precheck")


if __name__ == "__main__":
    unittest.main()
