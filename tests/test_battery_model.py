"""Physical checks for the optional shared-loop accumulator plate."""
from dataclasses import replace
import unittest
import json
import numpy as np

from model import Parameters, simulate
from battery_model import (BatteryParameters, battery_derivatives, battery_equilibrium,
    battery_exact_temperature, battery_heat_flows, capacities, initial_temperatures,
    optimize_battery, plate_equipment, simulate_battery, state_names)


class BatteryModelTests(unittest.TestCase):
    def setUp(self):
        self.p = replace(Parameters(), duration_s=600.)
        self.b = BatteryParameters(plate_enabled=True)

    def test_component_and_total_energy_in_both_orders(self):
        for order in ["Before motor", "After motor"]:
            b = replace(self.b, plate_position=order)
            t = np.array([55., 45., 40., 75., 35.])
            f = battery_heat_flows(self.p, b, t)
            e = plate_equipment(self.p, b); cw = e["water_capacity_w_k"]
            self.assertAlmostEqual(cw*(f["plate_out_c"]-f["plate_in_c"]), f["plate_to_coolant_w"], places=8)
            motor_in = f["plate_out_c"] if order == "Before motor" else f["pump_out_c"]
            self.assertAlmostEqual(cw*(f["motor_out_c"]-motor_in), f["jacket_w"], places=8)
            self.assertAlmostEqual(cw*(f["radiator_in_c"]-f["radiator_out_c"]), f["radiator_w"], places=8)
            stored = capacities(self.p, b)@battery_derivatives(self.p, b, t)
            net = b.heat_w+self.p.heat_w+e["pump_heat_w"]+e["external_heat_w"]-f["radiator_w"]-f["motor_air_w"]-f["housing_air_w"]
            self.assertAlmostEqual(stored, net, places=8)

    def test_plate_off_preserves_existing_motor_loop(self):
        b = replace(self.b, plate_enabled=False)
        r = simulate_battery(self.p, b)
        motor = simulate(self.p)
        np.testing.assert_allclose(r["data"][["motor_c", "coolant_c"]].iloc[-1],
                                   motor["data"][["motor_c", "coolant_c"]].iloc[-1], atol=2e-6)
        self.assertEqual(r["equipment"]["auxiliary_w"], motor["equipment"]["auxiliary_w"])

    def test_disconnected_battery_independent_of_fan_and_motor(self):
        b = replace(self.b, plate_enabled=False)
        a = simulate_battery(self.p, b)
        c = simulate_battery(replace(self.p, fan_rpm=4500., heat_w=100.), b)
        np.testing.assert_allclose(a["data"].battery_c, c["data"].battery_c, atol=2e-6)

    def test_matrix_solution_and_energy_ledger(self):
        r = simulate_battery(self.p, self.b)
        names = state_names(self.b)
        np.testing.assert_allclose(r["data"][names].iloc[-1],
            battery_exact_temperature(self.p, self.b, self.p.duration_s), atol=3e-6)
        self.assertLess(r["balance_residual_j"], .01)
        self.assertLess(abs(r["independent_balance_error_j"]), 5.)

    def test_uniform_ambient_no_heat_no_power_remains_uniform(self):
        p = replace(self.p, heat_w=0., pump_ref_power_w=0., initial_motor_c=25.)
        b = replace(self.b, heat_w=0., initial_battery_c=25., initial_housing_c=25.)
        r = simulate_battery(p, b)
        np.testing.assert_allclose(r["data"][state_names(b)], 25., atol=1e-8)

    def test_internal_insulation_limits_cell_cooling(self):
        strong = battery_equilibrium(self.p, replace(self.b, internal_resistance_k_w=.01))
        weak = battery_equilibrium(self.p, replace(self.b, internal_resistance_k_w=.1))
        self.assertGreater(weak["battery_c"], strong["battery_c"]+40.)
        self.assertAlmostEqual(weak["housing_c"], strong["housing_c"], places=7)

    def test_weak_plate_contact_approaches_uncooled_battery(self):
        r = simulate_battery(self.p, replace(self.b, contact_h_w_m2k=1e-10))
        off = simulate_battery(self.p, replace(self.b, plate_enabled=False))
        self.assertAlmostEqual(r["peak_battery_c"], off["peak_battery_c"], places=5)

    def test_warm_coolant_heats_plate(self):
        t = np.array([30., 30., 25., 80., 60.])
        f = battery_heat_flows(self.p, self.b, t)
        self.assertLess(f["plate_to_coolant_w"], 0.)

    def test_pump_off_stops_plate_fluid_heat_transfer(self):
        p = replace(self.p, pump_rpm=0.)
        f = battery_heat_flows(p, self.b, initial_temperatures(p, self.b))
        self.assertEqual(f["plate_to_coolant_w"], 0.)
        self.assertEqual(f["jacket_w"], 0.)
        self.assertEqual(f["radiator_w"], 0.)

    def test_both_battery_bounds_include_initial_condition(self):
        for initial in [20., 65.]:
            b = replace(self.b, initial_battery_c=initial)
            r = simulate_battery(self.p, b)
            self.assertFalse(r["battery_band_met"])
            self.assertLessEqual(r["minimum_battery_c"], initial)
            self.assertGreaterEqual(r["peak_battery_c"], initial)

    def test_cooling_only_optimizer_rejects_cold_equilibria(self):
        p = replace(self.p, heat_w=0., ambient_c=10., pump_ref_power_w=0.)
        grid, best = optimize_battery(p, replace(self.b, heat_w=0.), grid_size=3)
        self.assertIsNone(best)
        self.assertEqual(int(grid.feasible.sum()), 0)

    def test_optimizer_rejects_overheated_battery(self):
        _, best = optimize_battery(replace(self.p, ambient_c=65.), self.b, grid_size=3)
        self.assertIsNone(best)

    def test_constant_load_equilibrium_and_uncooled_analytic(self):
        for enabled in [True, False]:
            b = replace(self.b, plate_enabled=enabled)
            eq = battery_equilibrium(self.p, b)
            t = np.array([eq[k] for k in state_names(b)])
            np.testing.assert_allclose(battery_derivatives(self.p, b, t), 0., atol=1e-10)
            self.assertLess(abs(eq["balance_w"]), 1e-7)
            if not enabled:
                expected = self.p.ambient_c+b.heat_w/b.housing_air_g_w_k+b.heat_w*b.internal_resistance_k_w
                self.assertAlmostEqual(eq["battery_c"], expected, places=7)

    def test_downstream_plate_receives_hotter_coolant(self):
        before = battery_equilibrium(self.p, self.b)
        after = battery_equilibrium(self.p, replace(self.b, plate_position="After motor"))
        self.assertGreater(after["plate_in_c"], before["plate_in_c"])
        self.assertGreater(after["battery_c"], before["battery_c"])

    def test_isolated_core_matches_linear_heating(self):
        b = replace(self.b, plate_enabled=False, internal_resistance_k_w=1e18,
                    housing_air_g_w_k=0.)
        r = simulate_battery(self.p, b)
        expected = b.initial_battery_c+b.heat_w*self.p.duration_s/(b.mass_kg*b.cp_j_kgk)
        self.assertAlmostEqual(r["data"].battery_c.iloc[-1], expected, places=7)

    def test_metadata_is_json_serializable(self):
        r = simulate_battery(self.p, self.b)
        json.dumps({k: v for k, v in r.items() if k != "data"})

    def test_stiff_contact_extreme_remains_finite(self):
        b = replace(self.b, plate_area_m2=3., contact_h_w_m2k=20000.,
                    plate_mass_kg=.1, plate_cp_j_kgk=100.)
        r = simulate_battery(replace(self.p, duration_s=60.), b)
        self.assertTrue(np.isfinite(r["data"][state_names(b)].to_numpy()).all())
        self.assertLess(r["balance_residual_j"], .01)

    def test_upper_threshold_crossing_is_recorded(self):
        b = replace(self.b, initial_battery_c=59., initial_housing_c=59., heat_w=4000.)
        r = simulate_battery(replace(self.p, duration_s=120.), b)
        self.assertTrue(r["threshold_crossings_s"]["upper_s"])
        self.assertTrue(0 < r["threshold_crossings_s"]["upper_s"][0] < 120.)

    def test_invalid_parameters(self):
        for values in [dict(internal_resistance_k_w=0.), dict(contact_h_w_m2k=0.),
                       dict(plate_area_m2=-1.), dict(heat_w=float("nan")),
                       dict(minimum_c=61.), dict(plate_position="unknown")]:
            with self.assertRaises(ValueError):
                replace(self.b, **values).validate()


if __name__ == "__main__":
    unittest.main()
