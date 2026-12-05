"""Engineering missions. Targets are illustrative, not equipment ratings."""

from dataclasses import replace

MISSIONS = {
    "Endurance": {
        "description": "Complete a 20-minute variable-load run below 80 °C using at most 15 Wh of pump/fan energy.",
        "profile": "Endurance", "limit_c": 80.0, "budget_wh": 15.0,
        "ambient_c": 25.0, "heat_w": 2500.0, "duration_s": 1200.0,
    },
    "Hot day": {
        "description": "Reject a constant 3 kW motor heat load at 40 °C ambient for 20 minutes. Stay below 90 °C and 35 Wh.",
        "profile": "Constant", "limit_c": 90.0, "budget_wh": 35.0,
        "ambient_c": 40.0, "heat_w": 3000.0, "duration_s": 1200.0,
    },
    "Low auxiliary energy": {
        "description": "Complete a 20-minute constant 2.5 kW heat-load run below 80 °C using at most 10 Wh.",
        "profile": "Constant", "limit_c": 80.0, "budget_wh": 10.0,
        "ambient_c": 25.0, "heat_w": 2500.0, "duration_s": 1200.0,
    },
}


def mission_parameters(p, name):
    m = MISSIONS[name]
    # Mission initial temperatures are fixed, preventing an artificial advantage
    # from choosing an unrealistically cold motor or coolant.
    return replace(p, ambient_c=m["ambient_c"], heat_w=m["heat_w"],
                   duration_s=m["duration_s"], motor_limit_c=m["limit_c"],
                   initial_motor_c=m["ambient_c"] + 5,
                   initial_coolant_c=m["ambient_c"])


def evaluate(result, name):
    m = MISSIONS[name]
    thermal = result["peak_motor_c"] <= m["limit_c"]
    energy = result["auxiliary_wh"] <= m["budget_wh"]
    valid = result["coolant_range_ok"]
    return {"Temperature target": bool(thermal), "Energy budget": bool(energy),
            "Coolant model range": bool(valid), "Mission passed": bool(thermal and energy and valid)}
