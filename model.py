"""Motor cooling physics, independent of the Streamlit user interface.

The baseline 6 L/min flow matches the team's reported installed-loop average.
Its mapping to 3000 pump RPM and the other numerical defaults remain assumptions.
SI units are used internally. Temperatures are in degrees Celsius because only
temperature differences enter these constant-property sensible-heat balances.
"""

from dataclasses import asdict, dataclass, replace
from typing import Optional

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp
from scipy.linalg import expm
from scipy.optimize import minimize_scalar


@dataclass(frozen=True)
class Parameters:
    pump_rpm: float = 3000.0
    fan_rpm: float = 2250.0
    heat_w: float = 2500.0
    ambient_c: float = 25.0
    radiator_area_m2: float = 3.0  # Effective finned area, NOT frontal area.
    motor_mass_kg: float = 20.0
    motor_cp_j_kgk: float = 500.0
    coolant_mass_kg: float = 3.0
    coolant_cp_j_kgk: float = 4180.0
    coolant_density_kg_m3: float = 1000.0
    air_density_kg_m3: float = 1.2
    air_cp_j_kgk: float = 1005.0
    pump_ref_rpm: float = 6000.0
    pump_ref_l_min: float = 12.0  # Inferred to give 6 L/min at assumed 3000 RPM.
    pump_ref_power_w: float = 80.0  # Assumed model reference, NOT installed power.
    pump_heat_fraction: float = 0.8
    fan_ref_rpm: float = 4500.0
    fan_ref_m3_s: float = 0.25
    fan_ref_power_w: float = 120.0  # Unconfirmed placeholder, NOT the fan's rating.
    jacket_ua_ref_w_k: float = 200.0
    radiator_ua_ref_w_k: float = 150.0
    radiator_ref_area_m2: float = 3.0
    motor_air_g_w_k: float = 3.0
    natural_radiator_u_w_m2k: float = 2.0
    airflow_factor: float = 1.0
    ram_air_m_s: float = 0.0
    radiator_frontal_m2: float = 0.08
    external_heat_w: float = 0.0
    shielding_fraction: float = 0.0
    initial_motor_c: float = 30.0
    initial_coolant_c: float = 25.0
    duration_s: float = 1200.0
    motor_limit_c: float = 80.0  # Assumed study limit, NOT a manufacturer rating.
    coolant_limit_c: float = 95.0  # Conservative model-range guard, NOT a rating.

    def validate(self):
        values = asdict(self)
        if not all(np.isfinite(v) for v in values.values()):
            raise ValueError("Every model parameter must be finite.")
        positive = ["radiator_area_m2", "motor_mass_kg", "motor_cp_j_kgk",
                    "coolant_mass_kg", "coolant_cp_j_kgk", "coolant_density_kg_m3",
                    "air_density_kg_m3", "air_cp_j_kgk", "pump_ref_rpm",
                    "pump_ref_l_min", "fan_ref_rpm", "fan_ref_m3_s",
                    "jacket_ua_ref_w_k", "radiator_ua_ref_w_k",
                    "radiator_ref_area_m2", "radiator_frontal_m2", "duration_s"]
        if any(values[k] <= 0 for k in positive):
            raise ValueError("Masses, heat capacities, areas and reference flows must be positive.")
        nonnegative = ["pump_rpm", "fan_rpm", "heat_w", "pump_ref_power_w",
                       "fan_ref_power_w", "motor_air_g_w_k", "ram_air_m_s",
                       "external_heat_w", "airflow_factor", "natural_radiator_u_w_m2k"]
        if any(values[k] < 0 for k in nonnegative):
            raise ValueError("Speeds, heat inputs, conductances and power cannot be negative.")
        if not (0 <= self.pump_rpm <= self.pump_ref_rpm):
            raise ValueError("Pump RPM must be between zero and its reference maximum.")
        if not (0 <= self.fan_rpm <= self.fan_ref_rpm):
            raise ValueError("Fan RPM must be between zero and its reference maximum.")
        if not 0 <= self.pump_heat_fraction <= 1 or not 0 <= self.shielding_fraction <= 1:
            raise ValueError("Heat and shielding fractions must lie between zero and one.")
        if min(self.ambient_c, self.initial_motor_c, self.initial_coolant_c) <= -273.15:
            raise ValueError("Temperatures must exceed absolute zero.")
        return self


def equipment(p: Parameters) -> dict:
    """Reference-calibrated flow/power laws and effective heat conductances.

    Linear flow and cubic electrical power laws assume a fixed system resistance,
    similar operating points, and approximately constant efficiency. They are not
    substitutes for measured pump/fan curves. Ducting changes captured airflow,
    without claiming to solve aerodynamic pressure losses or fan operating points.
    """
    p.validate()
    rp, rf = p.pump_rpm / p.pump_ref_rpm, p.fan_rpm / p.fan_ref_rpm
    flow_l_min = p.pump_ref_l_min * rp
    mdot = flow_l_min / 60000.0 * p.coolant_density_kg_m3
    cw = mdot * p.coolant_cp_j_kgk
    airflow = p.airflow_factor * (p.fan_ref_m3_s * rf
                                  + p.ram_air_m_s * p.radiator_frontal_m2)
    ca = airflow * p.air_density_kg_m3 * p.air_cp_j_kgk
    pump_w = p.pump_ref_power_w * rp ** 3
    fan_w = p.fan_ref_power_w * rf ** 3
    jacket_ua = p.jacket_ua_ref_w_k * rp ** 0.8
    gj = cw * (-np.expm1(-jacket_ua / cw)) if cw > 0 else 0.0
    ua, eps, gr = 0.0, 0.0, 0.0
    if cw > 0 and ca > 0:
        air_ratio = airflow / p.fan_ref_m3_s
        # Assumed split of reference thermal resistance: 75% air, 25% water.
        ua = (p.radiator_ua_ref_w_k * p.radiator_area_m2 / p.radiator_ref_area_m2
              / (0.75 / air_ratio ** 0.65 + 0.25 / rp ** 0.8))
        cmin, cmax = min(cw, ca), max(cw, ca)
        ntu, cr = ua / cmin, cmin / cmax
        # Single-pass crossflow, both fluids unmixed, standard approximation.
        exponent = np.expm1(-cr * ntu ** 0.78) * ntu ** 0.22 / cr
        eps = float(np.clip(-np.expm1(exponent), 0.0, 1.0))
        gr = eps * cmin
    elif cw > 0:
        # Fan and ram air off: a prescribed natural-convection approximation.
        ua = p.natural_radiator_u_w_m2k * p.radiator_area_m2
        eps = float(-np.expm1(-ua / cw))
        gr = eps * cw
    return dict(flow_l_min=flow_l_min, mdot_kg_s=mdot, water_capacity_w_k=cw,
                air_m3_s=airflow, air_capacity_w_k=ca, pump_w=pump_w, fan_w=fan_w,
                auxiliary_w=pump_w + fan_w, pump_heat_w=p.pump_heat_fraction * pump_w,
                jacket_g_w_k=gj, radiator_g_w_k=gr, radiator_ua_w_k=ua,
                radiator_effectiveness=eps,
                external_heat_w=p.external_heat_w * (1 - p.shielding_fraction))


def heat_flows(p: Parameters, temperatures, e: Optional[dict] = None) -> dict:
    """Quasi-steady component balances around a series loop with a mixed reservoir.

    Reservoir -> pump -> motor jacket -> radiator -> reservoir. All coolant
    thermal storage is lumped at the reservoir. Component wall storage and pipe
    transport delays are neglected. This is a system model, not a winding hot-spot
    or CFD model. Positive radiator/motor-air heat flow means rejection to ambient.
    """
    e = equipment(p) if e is None else e
    tm, tc = np.asarray(temperatures)[:2]
    cw = e["water_capacity_w_k"]
    if cw > 0:
        pump_out = tc + e["pump_heat_w"] / cw
        qj = e["jacket_g_w_k"] * (tm - pump_out)
        motor_out = pump_out + qj / cw
        rad_in = motor_out + e["external_heat_w"] / cw
        qr = e["radiator_g_w_k"] * (rad_in - p.ambient_c)
        rad_out = rad_in - qr / cw
    else:
        qj = qr = 0.0
        pump_out = motor_out = rad_in = rad_out = np.nan
    qa = p.motor_air_g_w_k * (tm - p.ambient_c)
    return dict(jacket_w=qj, radiator_w=qr, motor_air_w=qa,
                pump_out_c=pump_out, motor_out_c=motor_out,
                radiator_in_c=rad_in, radiator_out_c=rad_out)


def derivatives(p: Parameters, temperatures, heat_w: float, e=None):
    e = equipment(p) if e is None else e
    f = heat_flows(p, temperatures, e)
    cm = p.motor_mass_kg * p.motor_cp_j_kgk
    cc = p.coolant_mass_kg * p.coolant_cp_j_kgk
    return np.array([(heat_w - f["jacket_w"] - f["motor_air_w"]) / cm,
                     (f["jacket_w"] + e["pump_heat_w"] + e["external_heat_w"]
                      - f["radiator_w"]) / cc])


def affine_system(p: Parameters, heat_w: Optional[float] = None):
    """Return A,b for dT/dt=A*T+b, for an independent matrix-exponential check."""
    e = equipment(p)
    q = p.heat_w if heat_w is None else heat_w
    b = derivatives(p, [0., 0.], q, e)
    a = np.column_stack([derivatives(p, x, q, e) - b
                         for x in ([1., 0.], [0., 1.])])
    return a, b


def equilibrium(p: Parameters) -> Optional[dict]:
    """A unique whole-system equilibrium, or None for a disconnected/singular loop."""
    a, b = affine_system(p)
    if np.linalg.matrix_rank(a) < 2:
        return None
    t = np.linalg.solve(a, -b)
    e, f = equipment(p), heat_flows(p, t)
    residual = p.heat_w + e["pump_heat_w"] + e["external_heat_w"] - f["radiator_w"] - f["motor_air_w"]
    return dict(motor_c=float(t[0]), coolant_c=float(t[1]),
                balance_w=float(residual), **f)


def load_segments(p: Parameters, profile="Constant"):
    if profile == "Constant":
        return [(0., p.duration_s, p.heat_w)]
    if profile == "Endurance":
        factors = [0.4, 1.0, 0.65, 1.25, 0.5]
    elif profile == "Load step":
        factors = [0.4, 1.0]
    else:
        raise ValueError("Unknown load profile.")
    edges = np.linspace(0, p.duration_s, len(factors) + 1)
    return [(float(a), float(b), p.heat_w * k)
            for a, b, k in zip(edges[:-1], edges[1:], factors)]


def simulate(p: Parameters, profile="Constant", sample_s=2.0,
             rtol=1e-8, atol=1e-9, max_step_s=5.0) -> dict:
    """Segmented RK45 with integrated energy ledgers and continuous peak search."""
    p.validate()
    if sample_s <= 0 or max_step_s <= 0:
        raise ValueError("Sampling interval and solver maximum step must be positive.")
    e = equipment(p)
    y0 = np.array([p.initial_motor_c, p.initial_coolant_c, 0., 0., 0.])
    frames, peaks, coolant_peaks = [], [], []
    for start, end, q in load_segments(p, profile):
        def rhs(_time, y):
            f = heat_flows(p, y, e)
            d = derivatives(p, y, q, e)
            return [d[0], d[1], q, f["radiator_w"], f["motor_air_w"]]
        sol = solve_ivp(rhs, (start, end), y0, method="RK45", dense_output=True,
                        rtol=rtol, atol=atol, max_step=max_step_s)
        if not sol.success:
            raise RuntimeError(sol.message)
        times = np.linspace(start, end, max(2, int(np.ceil((end-start)/sample_s))+1))
        values = sol.sol(times)
        # Each temperature has at most one stationary point on a constant-load
        # segment of this two-node passive linear network. Include both endpoints.
        for i, target in [(0, peaks), (1, coolant_peaks)]:
            opt = minimize_scalar(lambda t: -float(sol.sol(t)[i]),
                                  bounds=(start, end), method="bounded")
            target.extend([float(values[i, 0]), float(values[i, -1]), -float(opt.fun)])
        frame = pd.DataFrame(dict(time_s=times, motor_c=values[0], coolant_c=values[1],
                                  generated_j=values[2], rejected_j=values[3],
                                  motor_air_j=values[4], heat_w=q))
        # Keep both sides of a load step at the same time, so plotted loads and
        # independent trapezoidal energy quadrature retain the discontinuity.
        frames.append(frame)
        y0 = sol.y[:, -1]
    df = pd.concat(frames, ignore_index=True)
    flow_values = [heat_flows(p, t, e) for t in df[["motor_c", "coolant_c"]].to_numpy()]
    for key in flow_values[0]:
        df[key] = [f[key] for f in flow_values]
    cm = p.motor_mass_kg * p.motor_cp_j_kgk
    cc = p.coolant_mass_kg * p.coolant_cp_j_kgk
    df["stored_j"] = cm * (df.motor_c - p.initial_motor_c) + cc * (df.coolant_c - p.initial_coolant_c)
    df["auxiliary_j"] = e["auxiliary_w"] * df.time_s
    df["balance_residual_j"] = (df.generated_j +
        (e["pump_heat_w"] + e["external_heat_w"]) * df.time_s
        - df.rejected_j - df.motor_air_j - df.stored_j)
    net = df.heat_w + e["pump_heat_w"] + e["external_heat_w"] - df.radiator_w - df.motor_air_w
    # NumPy 1.26 compatibility.
    trap = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
    independent_error = float(trap(net, df.time_s) - df.stored_j.iloc[-1])
    energy_scale = max(float(df.generated_j.iloc[-1]) +
                       (e["pump_heat_w"]+e["external_heat_w"]) * p.duration_s, 1.0)
    maximum = max(peaks)
    liquid_columns = ["coolant_c", "pump_out_c", "motor_out_c", "radiator_in_c", "radiator_out_c"]
    # Check flowing component temperatures as well as mixed-reservoir temperature.
    # A low flow rate can produce a hot outlet even when the reservoir is cool.
    liquid_max = max(max(coolant_peaks), float(df[liquid_columns].max().max()))
    liquid_min = float(df[liquid_columns].min().min())
    return dict(data=df, equipment=e, equilibrium=equilibrium(p),
                peak_motor_c=maximum, peak_coolant_c=liquid_max,
                auxiliary_wh=e["auxiliary_w"] * p.duration_s / 3600,
                balance_residual_j=float(np.abs(df.balance_residual_j).max()),
                independent_balance_error_j=independent_error,
                independent_balance_error_pct=100 * abs(independent_error) / energy_scale,
                target_met=maximum <= p.motor_limit_c,
                coolant_range_ok=(liquid_min > 0 and liquid_max <= p.coolant_limit_c),
                parameters=asdict(p), profile=profile)


def optimize(p: Parameters, grid_size=25):
    """Lowest auxiliary-power feasible point on a declared steady-state RPM grid.

    Geometry, thermal load, ambient conditions and hardware reference values stay
    fixed. This is a discrete search, not a claim of a continuous/global optimum.
    """
    if grid_size < 2:
        raise ValueError("At least two speeds per equipment item are required.")
    rows = []
    for pump in np.linspace(0, p.pump_ref_rpm, grid_size):
        for fan in np.linspace(0, p.fan_ref_rpm, grid_size):
            candidate = replace(p, pump_rpm=float(pump), fan_rpm=float(fan))
            eq, e = equilibrium(candidate), equipment(candidate)
            tm = eq["motor_c"] if eq else np.nan
            tc = eq["coolant_c"] if eq else np.nan
            liquid = ([tc, eq["pump_out_c"], eq["motor_out_c"],
                       eq["radiator_in_c"], eq["radiator_out_c"]] if eq else [])
            valid = bool(eq and min(liquid) > 0 and max(liquid) <= p.coolant_limit_c)
            rows.append(dict(pump_rpm=pump, fan_rpm=fan, motor_c=tm, coolant_c=tc,
                             auxiliary_w=e["auxiliary_w"],
                             feasible=valid and tm <= p.motor_limit_c))
    df = pd.DataFrame(rows)
    feasible = df[df.feasible].sort_values(["auxiliary_w", "motor_c"])
    best = None if feasible.empty else feasible.iloc[0].to_dict()
    return df, best


def exact_temperature(p: Parameters, time_s: float):
    """Independent affine matrix-exponential solution for a constant load."""
    a, b = affine_system(p)
    augmented = np.zeros((3, 3))
    augmented[:2, :2], augmented[:2, 2] = a, b
    initial = np.array([p.initial_motor_c, p.initial_coolant_c, 1.])
    return (expm(augmented * time_s) @ initial)[:2]
