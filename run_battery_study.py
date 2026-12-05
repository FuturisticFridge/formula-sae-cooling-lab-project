"""Reproduce accumulator comparisons, sensitivity and shared-loop optimization."""
from dataclasses import asdict, replace
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from model import Parameters
from battery_model import (BatteryParameters, battery_equilibrium,
                           battery_exact_temperature, optimize_battery,
                           simulate_battery, state_names)
from battery_visuals import battery_network_plot, battery_temperature_plot

ROOT = Path(__file__).parent
RESULTS = ROOT/"results"; FIGURES = ROOT/"figures"


def run():
    p = replace(Parameters(), duration_s=3600.)
    b = BatteryParameters(plate_enabled=True)
    cases = {"Current accumulator: no plate": replace(b, plate_enabled=False),
             "Plate before motor": b,
             "Plate after motor": replace(b, plate_position="After motor")}
    rows, results = [], {}
    for i, (label, battery) in enumerate(cases.items()):
        r = simulate_battery(p, battery)
        results[label] = r
        r["data"].to_csv(RESULTS/f"battery_case_{i}.csv", index=False)
        eq = r["equilibrium"]
        rows.append(dict(case=label, duration_s=p.duration_s,
            peak_battery_c=r["peak_battery_c"], minimum_battery_c=r["minimum_battery_c"],
            final_battery_c=float(r["data"].battery_c.iloc[-1]),
            final_housing_c=float(r["data"].housing_c.iloc[-1]),
            equilibrium_battery_c=eq["battery_c"], equilibrium_housing_c=eq["housing_c"],
            battery_band_met=r["battery_band_met"], peak_motor_c=r["peak_motor_c"],
            auxiliary_wh=r["auxiliary_wh"], energy_residual_j=r["balance_residual_j"],
            coolant_range_ok=r["coolant_range_ok"]))
    pd.DataFrame(rows).to_csv(RESULTS/"battery_comparison.csv", index=False)
    fig = battery_temperature_plot(results["Plate before motor"], p, b,
                                   results["Current accumulator: no plate"])
    fig.savefig(FIGURES/"battery_plate_comparison.png", dpi=180); plt.close(fig)
    fig = battery_network_plot(b)
    fig.savefig(FIGURES/"battery_thermal_network.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(8.6, 4.3), layout="constrained")
    for label, r in results.items():
        ax.plot(r["data"].time_s/60, r["data"].battery_c, label=label)
    ax.axhspan(24,60,color="#d4ead9",alpha=.35)
    ax.axhline(60,ls=":",color="#477b56",label="Team upper bound: 60 °C")
    ax.set(xlabel="Time (min)",ylabel="Battery lumped temperature (°C)",title="Shared motor loop: illustrative 60-minute comparison")
    ax.legend(fontsize=8); ax.grid(alpha=.2)
    fig.savefig(FIGURES/"battery_routing_comparison.png",dpi=180);plt.close(fig)
    sensitivity = []
    for resistance in [.005,.01,.02,.04,.08,.16]:
        eq = battery_equilibrium(p, replace(b, internal_resistance_k_w=resistance))
        sensitivity.append(dict(internal_resistance_k_w=resistance,
                                battery_c=eq["battery_c"],housing_c=eq["housing_c"]))
    pd.DataFrame(sensitivity).to_csv(RESULTS/"battery_insulation_sensitivity.csv",index=False)
    grid, best = optimize_battery(p,b,25)
    grid.to_csv(RESULTS/"battery_optimization_grid.csv",index=False)
    # Independent lower-load illustration. This heat value is not a team fact.
    low_load = replace(b,heat_w=200.)
    lower_grid, lower_best = optimize_battery(p,low_load,25)
    lower_grid.to_csv(RESULTS/"battery_200w_optimization_grid.csv",index=False)
    lower_transient = None
    if lower_best:
        chosen = replace(p,pump_rpm=lower_best["pump_rpm"],fan_rpm=lower_best["fan_rpm"])
        lower_transient = simulate_battery(chosen, low_load)
        lower_transient["data"].to_csv(RESULTS/"battery_200w_optimized_history.csv",index=False)
    r = results["Plate before motor"]
    exact = battery_exact_temperature(p,b,p.duration_s)
    numerical = r["data"][state_names(b)].iloc[-1].to_numpy()
    summary = dict(team_battery_band_c=[24.,60.], motor_loop=asdict(p), battery_defaults=asdict(b),
        cases=rows, sensitivity=sensitivity,
        optimization_600w=dict(grid_size=25,feasible_points=int(grid.feasible.sum()),best=best),
        optimization_200w=dict(grid_size=25,feasible_points=int(lower_grid.feasible.sum()),best=lower_best,
            peak_battery_c=lower_transient["peak_battery_c"] if lower_transient else None,
            minimum_battery_c=lower_transient["minimum_battery_c"] if lower_transient else None),
        validation=dict(matrix_exponential_max_abs_error_k=float(np.max(np.abs(exact-numerical))),
                        integrated_energy_residual_j=r["balance_residual_j"],
                        independent_quadrature_error_j=r["independent_balance_error_j"]),
        caveats=["Proposed shared series loop; fixed flow mapping ignores added plate pressure loss.",
                 "All battery heat, thermal properties, contact and geometry values are assumptions.",
                 "Battery band is team supplied, not independently verified against a cell datasheet.",
                 "No heater, thermostat, individual cell hot spots, or measured calibration.",
                 "Uncooled high-temperature equilibrium is a mathematical extrapolation outside battery limits."])
    (RESULTS/"battery_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    (RESULTS/"battery_parameters.json").write_text(json.dumps({"motor_loop":asdict(p),"battery":asdict(b),"profile":"Constant"},indent=2)+"\n")
    print(json.dumps({"cases":rows,"optimization_200w":summary["optimization_200w"],"validation":summary["validation"]},indent=2))


if __name__ == "__main__":
    run()
