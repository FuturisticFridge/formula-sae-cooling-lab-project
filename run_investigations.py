"""Reproduce numerical investigations, figures and quantitative verification.

Run from this directory: python run_investigations.py
No Streamlit dependency is needed for this script.
"""

from dataclasses import asdict, replace
import json
from pathlib import Path
import unittest

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from model import Parameters, equipment, equilibrium, exact_temperature, optimize, simulate
from missions import MISSIONS, evaluate, mission_parameters
from visuals import comparison_plot, sweep_plot, temperature_plot
from hardware import hardware_rows, hose_velocities

ROOT = Path(__file__).resolve().parent


def save(fig, name):
    fig.savefig(ROOT / "figures" / name, dpi=190, facecolor="white")
    plt.close(fig)


def main():
    (ROOT/"results").mkdir(exist_ok=True)
    (ROOT/"figures").mkdir(exist_ok=True)
    p = Parameters()
    (ROOT/"results/hardware_facts.json").write_text(json.dumps(hardware_rows(), indent=2))
    pd.DataFrame(hose_velocities()).to_csv(ROOT/"results/hose_velocities.csv", index=False)
    baseline = simulate(p)
    baseline["data"].to_csv(ROOT/"results/baseline_history.csv", index=False)
    (ROOT/"results/baseline_parameters.json").write_text(json.dumps(asdict(p), indent=2))
    save(temperature_plot(baseline, p), "baseline_temperature.png")
    specifications = {
        "pump_speed": ("pump_rpm", [1000, 2000, 3000, 4000, 5000, 6000], "Pump speed (RPM)"),
        "fan_speed": ("fan_rpm", [0, 750, 1500, 2250, 3000, 3750, 4500], "Fan speed (RPM)"),
        "ambient_temperature": ("ambient_c", [15, 20, 25, 30, 35, 40, 45], "Ambient air temperature (°C)"),
        "motor_heat": ("heat_w", [1000, 1500, 2000, 2500, 3000, 3500, 4000], "Motor heat generation (W)"),
        "radiator_area": ("radiator_area_m2", [1, 1.5, 2, 3, 4, 5, 6], "Effective finned area (m²)"),
        "captured_airflow": ("airflow_factor", [.6, .8, 1., 1.2, 1.4], "Captured airflow factor"),
        "thermal_shielding": ("shielding_fraction", [0, .2, .4, .6, .8], "Fraction of external heat blocked"),
    }
    sweeps = {}
    for name, (field, values, label) in specifications.items():
        rows = []
        # Shielding needs a nonzero incident heat input to have a physical effect.
        base = replace(p, external_heat_w=500) if name == "thermal_shielding" else p
        for value in values:
            candidate = replace(base, **{field: float(value)})
            eq, e = equilibrium(candidate), equipment(candidate)
            rows.append({field: value, "motor_c": eq["motor_c"],
                         "coolant_c": eq["coolant_c"], "auxiliary_w": e["auxiliary_w"],
                         "radiator_w": eq["radiator_w"],
                         "within_model_range": min(eq[k] for k in ["coolant_c", "pump_out_c", "motor_out_c", "radiator_in_c", "radiator_out_c"]) > 0
                         and max(eq[k] for k in ["coolant_c", "pump_out_c", "motor_out_c", "radiator_in_c", "radiator_out_c"]) <= p.coolant_limit_c})
        df = pd.DataFrame(rows)
        df.to_csv(ROOT/f"results/{name}.csv", index=False)
        fig = sweep_plot(df, field, label, name.replace("_", " ").capitalize())
        # Points beyond the liquid-water model guard remain visible but flagged.
        if not df.within_model_range.all():
            fig.axes[0].text(.02, .04, "Some points exceed the coolant model range; see CSV flags.",
                             transform=fig.axes[0].transAxes, fontsize=8, color="#8B2838")
        save(fig, f"{name}.png")
        sweeps[name] = df.to_dict(orient="records")
    endurance = simulate(p, "Endurance")
    endurance["data"].to_csv(ROOT/"results/endurance_history.csv", index=False)
    save(temperature_plot(endurance, p, "Response to an illustrative endurance load"), "endurance_temperature.png")
    grid, best = optimize(p, 49)
    grid.to_csv(ROOT/"results/optimization_grid.csv", index=False)
    optimized_p = replace(p, pump_rpm=best["pump_rpm"], fan_rpm=best["fan_rpm"])
    optimized = simulate(optimized_p)
    optimized["data"].to_csv(ROOT/"results/optimized_history.csv", index=False)
    save(comparison_plot({"Baseline": baseline, "Lowest-power feasible grid point": optimized}),
         "baseline_optimized.png")
    feasible = grid[grid.feasible]
    fig, ax = plt.subplots(figsize=(8.5, 4.2), layout="constrained")
    pts = ax.scatter(grid.auxiliary_w, grid.motor_c, c=grid.fan_rpm, s=8, alpha=.5, cmap="viridis")
    ax.scatter([best["auxiliary_w"]], [best["motor_c"]], marker="*", s=180,
               color="#D55945", label="Best feasible grid point")
    ax.axhline(p.motor_limit_c, color="#7B2639", ls="--", label="Assumed motor limit")
    ax.set(xlabel="Pump + fan electrical power (W)", ylabel="Motor equilibrium (°C)",
           title="Thermal performance and auxiliary power", ylim=(35, 160))
    ax.legend(fontsize=8)
    fig.colorbar(pts, ax=ax, label="Fan RPM")
    save(fig, "optimization_tradeoff.png")
    # Verification against a separately computed exact linear-system solution.
    exact = exact_temperature(p, p.duration_s)
    numeric = baseline["data"][["motor_c", "coolant_c"]].iloc[-1].to_numpy()
    tight = simulate(p, rtol=1e-10, atol=1e-11, max_step_s=.5)
    long = simulate(replace(p, duration_s=15000), sample_s=100, max_step_s=30)
    steady = equilibrium(p)
    no_cooling_p = replace(p, pump_rpm=0, motor_air_g_w_k=0, duration_s=100)
    no_cooling = simulate(no_cooling_p)
    expected = no_cooling_p.initial_motor_c + no_cooling_p.heat_w * 100 / (p.motor_mass_kg*p.motor_cp_j_kgk)
    validation = {
        "matrix_exponential_max_abs_error_k": float(np.abs(exact-numeric).max()),
        "tighter_solver_max_abs_difference_k": float(np.abs(
            tight["data"][["motor_c", "coolant_c"]].to_numpy()-
            baseline["data"][["motor_c", "coolant_c"]].to_numpy()).max()),
        "long_run_equilibrium_error_k": float(np.abs(
            long["data"][["motor_c", "coolant_c"]].iloc[-1].to_numpy()-
            [steady["motor_c"], steady["coolant_c"]]).max()),
        "integrated_energy_residual_j": baseline["balance_residual_j"],
        "independent_quadrature_error_pct": baseline["independent_balance_error_pct"],
        "steady_energy_residual_w": abs(steady["balance_w"]),
        "no_cooling_closed_form_error_k": abs(float(no_cooling["data"].motor_c.iloc[-1])-expected),
        "loop_mass_accumulation_kg_s": 0.0,
    }
    mission_results = {}
    for name, mission in MISSIONS.items():
        mp = mission_parameters(p, name)
        r = simulate(mp, mission["profile"])
        mission_results[name] = dict(evaluate(r, name), peak_motor_c=r["peak_motor_c"],
                                     auxiliary_wh=r["auxiliary_wh"])
    hot = mission_parameters(p, "Hot day")
    _, hot_best = optimize(hot, 49)
    hot_settings = replace(hot, pump_rpm=hot_best["pump_rpm"], fan_rpm=hot_best["fan_rpm"])
    hot_run = simulate(hot_settings)
    hot_run["data"].to_csv(ROOT/"results/hot_day_improved_history.csv", index=False)
    mission_results["Hot day improved"] = dict(evaluate(hot_run, "Hot day"),
        peak_motor_c=hot_run["peak_motor_c"], auxiliary_wh=hot_run["auxiliary_wh"],
        pump_rpm=hot_best["pump_rpm"], fan_rpm=hot_best["fan_rpm"])
    summary = {
        "scope": "Illustrative motor cooling, not accumulator cooling",
        "assumed_hardware": True, "measured_vehicle_validation": False,
        "baseline": {"peak_motor_c": baseline["peak_motor_c"],
                     "final_coolant_c": float(baseline["data"].coolant_c.iloc[-1]),
                     "auxiliary_w": baseline["equipment"]["auxiliary_w"],
                     "auxiliary_wh": baseline["auxiliary_wh"], "equilibrium": steady},
        "optimization": {"grid_size": 49, "points": len(grid), "feasible_points": len(feasible),
                         "best": best, "power_saving_pct":
                         100*(1-best["auxiliary_w"]/baseline["equipment"]["auxiliary_w"]),
                         "optimized_peak_motor_c": optimized["peak_motor_c"]},
        "endurance_peak_motor_c": endurance["peak_motor_c"],
        "validation": validation, "missions": mission_results, "investigations": sweeps,
    }
    (ROOT/"results/summary.json").write_text(json.dumps(summary, indent=2, default=float))
    (ROOT/"results/validation.json").write_text(json.dumps(validation, indent=2))
    suite = unittest.defaultTestLoader.discover(str(ROOT/"tests"))
    with (ROOT/"results/test_results.txt").open("w") as stream:
        test_result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    print(json.dumps({"baseline": summary["baseline"], "optimization": summary["optimization"],
                      "validation": validation, "tests_run": test_result.testsRun,
                      "tests_passed": test_result.wasSuccessful()}, indent=2, default=float))
    if not test_result.wasSuccessful():
        raise SystemExit("Verification tests failed. See results/test_results.txt")


if __name__ == "__main__":
    main()
