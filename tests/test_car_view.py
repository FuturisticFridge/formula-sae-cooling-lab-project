"""Check that the car view carries solver data, including limiting cases."""

from dataclasses import replace
import json
import re
import unittest

from battery_model import BatteryParameters, simulate_battery
from car_view import car_view_data, car_view_html
from model import Parameters, simulate


class CarViewTests(unittest.TestCase):
    def test_nominal_view_carries_baseline_and_energy_ledger(self):
        params = Parameters()
        result = simulate(params)
        view = car_view_data(params, result)
        self.assertEqual(view["plate"], "off")
        self.assertEqual(view["flow_l_min"], 6.0)
        self.assertAlmostEqual(view["samples"]["motor_c"][-1], 78.01, places=2)
        self.assertEqual(view["samples"]["radiator_w"][-1], result["data"].radiator_w.iloc[-1])
        self.assertAlmostEqual(view["samples"]["auxiliary_j"][-1] / 3600, result["auxiliary_wh"])

    def test_load_step_keeps_both_sides_and_continuous_temperature(self):
        params = replace(Parameters(), duration_s=61.0)
        view = car_view_data(params, simulate(params, profile="Load step"))
        data = view["samples"]
        boundaries = [i for i, (left, right) in enumerate(zip(data["time_s"], data["time_s"][1:]))
                      if left == right]
        self.assertEqual(len(boundaries), 1)
        i = boundaries[0]
        self.assertLess(data["motor_heat_w"][i], data["motor_heat_w"][i + 1])
        self.assertAlmostEqual(data["motor_c"][i], data["motor_c"][i + 1], places=10)
        self.assertEqual(data["time_s"][-1], params.duration_s)

    def test_pump_off_serializes_an_unavailable_port_and_ram_air_still_exists(self):
        params = replace(Parameters(), pump_rpm=0, fan_rpm=0, ram_air_m_s=8, duration_s=60.)
        html = car_view_html(params, simulate(params))
        payload = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', html)[1]
        view = json.loads(payload)
        self.assertEqual(view["flow_l_min"], 0)
        self.assertEqual(view["air_m3_s"], view["ram_air_m3_s"])
        self.assertGreater(view["air_m3_s"], 0)
        self.assertIsNone(view["samples"]["radiator_in_c"][0])
        self.assertIsNone(view["samples"]["radiator_out_c"][-1])
        self.assertEqual(view["samples"]["radiator_w"][-1], 0)

    def test_zero_forced_air_retains_modeled_natural_convection(self):
        params = replace(Parameters(), fan_rpm=0, duration_s=60.)
        view = car_view_data(params, simulate(params))
        self.assertEqual(view["air_m3_s"], 0)
        self.assertEqual(view["fan_w"], 0)
        self.assertGreater(view["samples"]["radiator_w"][-1], 0)

    def test_battery_routes_and_signed_plate_transfer(self):
        params = replace(Parameters(), duration_s=60.)
        settings = BatteryParameters(plate_enabled=True, initial_plate_c=20.)
        off = replace(settings, plate_enabled=False)
        comparison = simulate_battery(params, off)
        inactive = car_view_data(params, comparison, battery=off)
        self.assertIsNone(inactive["samples"].get("plate_c"))
        self.assertEqual(inactive["battery_band_c"], [24., 60.])
        for route in ("before", "after"):
            with self.subTest(route=route):
                battery = replace(settings, plate_position=f"{route.title()} motor")
                view = car_view_data(params, simulate_battery(params, battery), battery, comparison)
                self.assertEqual(view["plate"], route)
                self.assertLess(view["samples"]["plate_to_coolant_w"][0], 0)
                self.assertEqual(view["samples"]["paired_battery_c"], comparison["data"].battery_c.to_list())


if __name__ == "__main__":
    unittest.main()
