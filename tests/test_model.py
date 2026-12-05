"""Physical limiting cases and independent quantitative verification.

Run: python -m unittest discover -s tests -v
"""

from dataclasses import replace
import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model import (Parameters, derivatives, equipment, equilibrium, exact_temperature,
                   heat_flows, optimize, simulate)
from missions import evaluate, mission_parameters


class PhysicalModelTests(unittest.TestCase):
    def setUp(self):
        self.p = Parameters()

    def test_invalid_inputs_rejected(self):
        for changes in [dict(motor_mass_kg=0), dict(heat_w=-1),
                        dict(pump_rpm=7000), dict(shielding_fraction=1.2),
                        dict(radiator_area_m2=float("nan"))]:
            with self.assertRaises(ValueError):
                equipment(replace(self.p, **changes))

    def test_flow_units_and_reference_power(self):
        e = equipment(replace(self.p, pump_rpm=6000, fan_rpm=4500))
        self.assertAlmostEqual(e["mdot_kg_s"], .2)
        self.assertAlmostEqual(e["auxiliary_w"], 200.)
        self.assertAlmostEqual(equipment(self.p)["auxiliary_w"], 25.)
        self.assertAlmostEqual(equipment(self.p)["flow_l_min"], 6.)
        self.assertAlmostEqual(equipment(self.p)["mdot_kg_s"], .1)

    def test_heat_exchanger_capacity_bound(self):
        for pump in [100, 1000, 6000]:
            for fan in [100, 2250, 4500]:
                e = equipment(replace(self.p, pump_rpm=pump, fan_rpm=fan))
                self.assertGreaterEqual(e["radiator_effectiveness"], 0)
                self.assertLessEqual(e["radiator_effectiveness"], 1)
                self.assertLessEqual(e["radiator_g_w_k"],
                                     min(e["water_capacity_w_k"], e["air_capacity_w_k"]))

    def test_pump_off_stops_forced_heat_transport(self):
        p = replace(self.p, pump_rpm=0)
        f = heat_flows(p, [80, 30])
        self.assertEqual(f["jacket_w"], 0)
        self.assertEqual(f["radiator_w"], 0)
        self.assertIsNone(equilibrium(p))

    def test_no_heat_uniform_ambient_remains_constant(self):
        p = replace(self.p, heat_w=0, pump_ref_power_w=0, fan_ref_power_w=0,
                    initial_motor_c=25, initial_coolant_c=25)
        r = simulate(p)
        np.testing.assert_allclose(r["data"][["motor_c", "coolant_c"]], 25, atol=1e-10)

    def test_motor_no_cooling_matches_closed_form(self):
        p = replace(self.p, pump_rpm=0, motor_air_g_w_k=0, duration_s=100)
        r = simulate(p)
        expected = p.initial_motor_c + p.heat_w * p.duration_s / (p.motor_mass_kg*p.motor_cp_j_kgk)
        self.assertAlmostEqual(r["data"].motor_c.iloc[-1], expected, places=9)

    def test_component_energy_balances(self):
        e = equipment(self.p)
        f = heat_flows(self.p, [80, 50], e)
        cw = e["water_capacity_w_k"]
        self.assertAlmostEqual(f["jacket_w"], cw*(f["motor_out_c"]-f["pump_out_c"]), places=9)
        self.assertAlmostEqual(f["radiator_w"], cw*(f["radiator_in_c"]-f["radiator_out_c"]), places=9)

    def test_whole_system_instantaneous_balance(self):
        for temp in [[30, 25], [80, 50], [10, 40]]:
            p = replace(self.p, external_heat_w=500, shielding_fraction=.3)
            e, f = equipment(p), heat_flows(p, temp)
            d = derivatives(p, temp, p.heat_w)
            storage = p.motor_mass_kg*p.motor_cp_j_kgk*d[0] + p.coolant_mass_kg*p.coolant_cp_j_kgk*d[1]
            boundary = p.heat_w + e["pump_heat_w"] + e["external_heat_w"] - f["radiator_w"]-f["motor_air_w"]
            self.assertAlmostEqual(storage, boundary, places=9)

    def test_steady_state_derivative_is_zero(self):
        eq = equilibrium(self.p)
        np.testing.assert_allclose(derivatives(self.p, [eq["motor_c"], eq["coolant_c"]], self.p.heat_w), 0, atol=1e-10)

    def test_long_transient_reaches_equilibrium(self):
        p = replace(self.p, duration_s=15000)
        r = simulate(p, sample_s=100, max_step_s=30)
        eq = equilibrium(p)
        np.testing.assert_allclose(r["data"][["motor_c", "coolant_c"]].iloc[-1],
                                   [eq["motor_c"], eq["coolant_c"]], atol=1e-6)

    def test_rk45_matches_independent_matrix_exponential(self):
        for p in [self.p, replace(self.p, pump_rpm=0),
                  replace(self.p, ambient_c=40, heat_w=4500, fan_rpm=4000)]:
            r = simulate(p)
            np.testing.assert_allclose(r["data"][["motor_c", "coolant_c"]].iloc[-1],
                                       exact_temperature(p, p.duration_s), atol=1e-6)

    def test_solver_tolerance_stability(self):
        a = simulate(self.p, rtol=1e-6, max_step_s=10)
        b = simulate(self.p, rtol=1e-10, max_step_s=.5)
        np.testing.assert_allclose(a["data"][["motor_c", "coolant_c"]],
                                   b["data"][["motor_c", "coolant_c"]], atol=1e-5)

    def test_independent_energy_quadrature(self):
        r = simulate(self.p, "Endurance", sample_s=1)
        self.assertLess(r["independent_balance_error_pct"], .01)
        self.assertLess(r["balance_residual_j"], 1e-4)

    def test_ambient_temperature_shift(self):
        a = equilibrium(self.p)
        b = equilibrium(replace(self.p, ambient_c=35))
        self.assertAlmostEqual(b["motor_c"]-a["motor_c"], 10, places=8)

    def test_more_area_or_fan_improves_temperature(self):
        base = equilibrium(self.p)["motor_c"]
        self.assertLess(equilibrium(replace(self.p, radiator_area_m2=4))["motor_c"], base)
        self.assertLess(equilibrium(replace(self.p, fan_rpm=3500))["motor_c"], base)

    def test_optimization_returns_lowest_feasible_grid_power(self):
        grid, best = optimize(self.p, 13)
        self.assertIsNotNone(best)
        self.assertLessEqual(best["motor_c"], self.p.motor_limit_c)
        self.assertEqual(best["auxiliary_w"], grid[grid.feasible].auxiliary_w.min())
        _, impossible = optimize(replace(self.p, ambient_c=60, motor_limit_c=40), 5)
        self.assertIsNone(impossible)

    def test_mission_targets_do_not_change_initial_temperature(self):
        a = mission_parameters(self.p, "Endurance")
        b = mission_parameters(replace(self.p, initial_motor_c=1), "Endurance")
        self.assertEqual(a.initial_motor_c, b.initial_motor_c)
        self.assertIsInstance(evaluate(simulate(a, "Endurance"), "Endurance")["Mission passed"], bool)

    def test_hot_outlet_flags_model_range_even_with_cool_reservoir(self):
        p = replace(self.p, pump_rpm=50, external_heat_w=3000, duration_s=60)
        r = simulate(p)
        self.assertLess(r["data"].coolant_c.iloc[0], p.coolant_limit_c)
        self.assertGreater(r["data"].radiator_in_c.iloc[0], p.coolant_limit_c)
        self.assertFalse(r["coolant_range_ok"])


if __name__ == "__main__":
    unittest.main()
