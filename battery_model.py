"""Accumulator and optional housing-contact plate in the existing motor loop.

The 24--60 C battery band and existing pack construction are team supplied.
All battery thermal properties, heat loads, contact data and proposed geometry
are illustrative inputs. Lumped battery temperature cannot resolve a hottest cell.
"""
from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp
from scipy.linalg import expm

from model import Parameters, equipment, load_segments
from hardware import BATTERY_MINIMUM_C, BATTERY_MAXIMUM_C


@dataclass(frozen=True)
class BatteryParameters:
    plate_enabled: bool = False
    plate_position: str = "Before motor"
    heat_w: float = 600.0
    mass_kg: float = 45.0
    cp_j_kgk: float = 900.0
    housing_mass_kg: float = 8.0
    housing_cp_j_kgk: float = 900.0
    internal_resistance_k_w: float = 0.04  # Effective modules/insulation path.
    housing_air_g_w_k: float = 2.0  # Natural exchange, no dedicated air cooling.
    plate_area_m2: float = 0.2
    contact_h_w_m2k: float = 1000.0
    housing_thickness_m: float = 0.003
    housing_k_w_mk: float = 167.0
    plate_mass_kg: float = 2.0
    plate_cp_j_kgk: float = 900.0
    plate_u_ref_w_m2k: float = 1000.0  # Plate-to-water UA/area at ref flow.
    initial_battery_c: float = 30.0
    initial_housing_c: float = 30.0
    initial_plate_c: float = 25.0
    minimum_c: float = BATTERY_MINIMUM_C  # Team-supplied lower operating bound.
    maximum_c: float = BATTERY_MAXIMUM_C  # Team-supplied upper operating bound.

    def validate(self):
        if type(self.plate_enabled) is not bool:
            raise ValueError("Plate enabled must be true or false.")
        if self.plate_position not in ("Before motor", "After motor"):
            raise ValueError("Select Before motor or After motor for plate position.")
        values = {k: v for k, v in asdict(self).items()
                  if k not in ("plate_enabled", "plate_position")}
        if not all(np.isfinite(v) for v in values.values()):
            raise ValueError("Battery parameters must be finite.")
        nonnegative = {"heat_w", "housing_air_g_w_k"}
        temperatures = {"initial_battery_c", "initial_housing_c", "initial_plate_c",
                        "minimum_c", "maximum_c"}
        if any(v <= 0 for k, v in values.items() if k not in nonnegative | temperatures):
            raise ValueError("Battery masses, capacities, areas and resistances must be positive.")
        if any(values[k] < 0 for k in nonnegative):
            raise ValueError("Battery heat and ambient conductance cannot be negative.")
        if min(values[k] for k in temperatures) <= -273.15:
            raise ValueError("Battery temperatures must exceed absolute zero.")
        if self.minimum_c >= self.maximum_c:
            raise ValueError("Battery lower bound must be below its upper bound.")
        return self


def state_names(b):
    return (["battery_c", "housing_c", "plate_c", "motor_c", "coolant_c"]
            if b.plate_enabled else ["battery_c", "housing_c", "motor_c", "coolant_c"])


def initial_temperatures(p, b):
    values = dict(battery_c=b.initial_battery_c, housing_c=b.initial_housing_c,
                  plate_c=b.initial_plate_c, motor_c=p.initial_motor_c,
                  coolant_c=p.initial_coolant_c)
    return np.array([values[k] for k in state_names(b)])


def capacities(p, b):
    values = dict(battery_c=b.mass_kg*b.cp_j_kgk,
                  housing_c=b.housing_mass_kg*b.housing_cp_j_kgk,
                  plate_c=b.plate_mass_kg*b.plate_cp_j_kgk,
                  motor_c=p.motor_mass_kg*p.motor_cp_j_kgk,
                  coolant_c=p.coolant_mass_kg*p.coolant_cp_j_kgk)
    return np.array([values[k] for k in state_names(b)])


def plate_equipment(p, b):
    p.validate(); b.validate()
    e = equipment(p)
    # Effective internal R stays independent of contact area: unknown internal
    # geometry and spreading cannot be inferred from an external plate footprint.
    r_contact = (1 / (b.contact_h_w_m2k * b.plate_area_m2)
                 + b.housing_thickness_m / (b.housing_k_w_mk * b.plate_area_m2))
    ua = b.plate_u_ref_w_m2k*b.plate_area_m2*(p.pump_rpm/p.pump_ref_rpm)**0.8
    cw = e["water_capacity_w_k"]
    gp = cw*(-np.expm1(-ua/cw)) if b.plate_enabled and cw > 0 else 0.0
    return dict(e, plate_g_w_k=float(gp), contact_resistance_k_w=r_contact,
                contact_g_w_k=1/r_contact if b.plate_enabled else 0.0,
                internal_g_w_k=1/b.internal_resistance_k_w)


def battery_heat_flows(p, b, temperatures, e=None):
    e = plate_equipment(p, b) if e is None else e
    t = dict(zip(state_names(b), temperatures))
    qb_h = e["internal_g_w_k"]*(t["battery_c"]-t["housing_c"])
    qh_a = b.housing_air_g_w_k*(t["housing_c"]-p.ambient_c)
    qm_a = p.motor_air_g_w_k*(t["motor_c"]-p.ambient_c)
    qh_p = e["contact_g_w_k"]*(t["housing_c"]-t.get("plate_c", t["housing_c"]))
    cw = e["water_capacity_w_k"]
    qpc = qj = qr = 0.0
    pump_out = motor_out = plate_in = plate_out = rad_in = rad_out = np.nan
    if cw > 0:
        pump_out = t["coolant_c"]+e["pump_heat_w"]/cw
        if b.plate_enabled and b.plate_position == "Before motor":
            plate_in = pump_out
            qpc = e["plate_g_w_k"]*(t["plate_c"]-plate_in)
            plate_out = plate_in+qpc/cw
            qj = e["jacket_g_w_k"]*(t["motor_c"]-plate_out)
            motor_out = plate_out+qj/cw
            rad_in = motor_out+e["external_heat_w"]/cw
        else:
            qj = e["jacket_g_w_k"]*(t["motor_c"]-pump_out)
            motor_out = pump_out+qj/cw
            if b.plate_enabled:
                plate_in = motor_out
                qpc = e["plate_g_w_k"]*(t["plate_c"]-plate_in)
                plate_out = plate_in+qpc/cw
                rad_in = plate_out+e["external_heat_w"]/cw
            else:
                rad_in = motor_out+e["external_heat_w"]/cw
        qr = e["radiator_g_w_k"]*(rad_in-p.ambient_c)
        rad_out = rad_in-qr/cw
    return dict(battery_to_housing_w=qb_h, housing_to_plate_w=qh_p,
                plate_to_coolant_w=qpc, housing_air_w=qh_a, motor_air_w=qm_a,
                jacket_w=qj, radiator_w=qr, pump_out_c=pump_out,
                motor_out_c=motor_out, plate_in_c=plate_in, plate_out_c=plate_out,
                radiator_in_c=rad_in, radiator_out_c=rad_out)


def battery_derivatives(p, b, temperatures, factor=1.0, e=None):
    e = plate_equipment(p, b) if e is None else e
    f = battery_heat_flows(p, b, temperatures, e)
    rates = [b.heat_w*factor-f["battery_to_housing_w"],
             f["battery_to_housing_w"]-f["housing_to_plate_w"]-f["housing_air_w"]]
    if b.plate_enabled:
        rates.append(f["housing_to_plate_w"]-f["plate_to_coolant_w"])
    rates.extend([p.heat_w*factor-f["jacket_w"]-f["motor_air_w"],
                  f["jacket_w"]+f["plate_to_coolant_w"]+e["pump_heat_w"]
                  +e["external_heat_w"]-f["radiator_w"]])
    return np.array(rates)/capacities(p, b)


def battery_affine_system(p, b, factor=1.0):
    e = plate_equipment(p, b)
    n = len(state_names(b))
    offset = battery_derivatives(p, b, np.zeros(n), factor, e)
    matrix = np.column_stack([battery_derivatives(p, b, x, factor, e)-offset
                              for x in np.eye(n)])
    return matrix, offset


def battery_equilibrium(p, b):
    a, offset = battery_affine_system(p, b)
    if np.linalg.matrix_rank(a) < len(a):
        return None
    values = np.linalg.solve(a, -offset)
    f = battery_heat_flows(p, b, values)
    e = plate_equipment(p, b)
    balance = (b.heat_w+p.heat_w+e["pump_heat_w"]+e["external_heat_w"]
               -f["radiator_w"]-f["housing_air_w"]-f["motor_air_w"])
    return dict(zip(state_names(b), map(float, values)), balance_w=float(balance), **f)


def battery_exact_temperature(p, b, time_s):
    a, offset = battery_affine_system(p, b)
    n = len(a)
    augmented = np.zeros((n+1, n+1))
    augmented[:n, :n], augmented[:n, n] = a, offset
    return (expm(augmented*time_s) @ np.r_[initial_temperatures(p, b), 1.])[:n]


def simulate_battery(p: Parameters, b: BatteryParameters, profile="Constant", sample_s=2.0):
    """Four/five-node Radau, threshold events, extrema and total energy ledger.

    A selected load profile scales motor AND battery heat by the same factors.
    Pump/fan settings are fixed during each run. Plate off retains the motor loop.
    Negative plate heat flow represents heating by coolant and is not clipped.
    """
    e = plate_equipment(p, b)
    if sample_s <= 0 or not np.isfinite(sample_s):
        raise ValueError("Sampling interval must be finite and positive.")
    names = state_names(b); n = len(names)
    t0 = initial_temperatures(p, b)
    y0 = np.r_[t0, np.zeros(4)]
    frames, extrema, crossings = [], [], {"lower_s": [], "upper_s": []}
    liquid_keys = ["coolant_c", "pump_out_c", "motor_out_c", "radiator_in_c", "radiator_out_c"]
    if b.plate_enabled:
        liquid_keys += ["plate_in_c", "plate_out_c"]
    for start, end, factor in load_segments(replace(p, heat_w=1.0), profile):
        a, offset = battery_affine_system(p, b, factor)
        def rhs(_t, y):
            f = battery_heat_flows(p, b, y[:n], e)
            return np.r_[a@y[:n]+offset, b.heat_w*factor, p.heat_w*factor,
                         f["radiator_w"], f["housing_air_w"]+f["motor_air_w"]]
        # Liquid port temperatures are affine functions of storage temperatures.
        # Their time derivatives therefore use fixed rows times dT/dt.
        flow_zero = battery_heat_flows(p, b, np.zeros(n), e)
        monitors = list(np.eye(n))
        if e["water_capacity_w_k"] > 0:
            for key in liquid_keys[1:]:
                monitors.append(np.array([battery_heat_flows(p, b, x, e)[key]-flow_zero[key]
                                          for x in np.eye(n)]))
        events = []
        for row in monitors:
            def stationary(_t, y, row=row):
                return float(row@(a@y[:n]+offset))
            events.append(stationary)
        for threshold in [b.minimum_c, b.maximum_c]:
            def crossing(_t, y, threshold=threshold):
                return y[0]-threshold
            events.append(crossing)
        sol = solve_ivp(rhs, (start, end), y0, method="Radau", dense_output=True, events=events,
                        rtol=1e-8, atol=1e-9, max_step=5.0)
        if not sol.success:
            raise RuntimeError(sol.message)
        times = np.linspace(start, end, max(2, int(np.ceil((end-start)/sample_s))+1))
        values = sol.sol(times)
        frame = pd.DataFrame(dict(time_s=times, **dict(zip(names, values[:n])),
                                  battery_generated_j=values[n], motor_generated_j=values[n+1],
                                  rejected_j=values[n+2], ambient_loss_j=values[n+3],
                                  battery_heat_w=b.heat_w*factor, motor_heat_w=p.heat_w*factor))
        frames.append(frame)
        # Include every detected storage/port extremum and both segment endpoints.
        critical = np.unique(np.concatenate(([start, end], *sol.t_events[:-2])))
        extrema.extend(sol.sol(critical)[:n].T)
        crossings["lower_s"].extend(map(float, sol.t_events[-2]))
        crossings["upper_s"].extend(map(float, sol.t_events[-1]))
        y0 = sol.y[:, -1]
    df = pd.concat(frames, ignore_index=True)
    for key in battery_heat_flows(p, b, t0, e):
        df[key] = [battery_heat_flows(p, b, x, e)[key] for x in df[names].to_numpy()]
    df["stored_j"] = (df[names].to_numpy()-t0)@capacities(p, b)
    df["auxiliary_j"] = e["auxiliary_w"]*df.time_s
    df["balance_residual_j"] = (df.battery_generated_j+df.motor_generated_j
        +(e["pump_heat_w"]+e["external_heat_w"])*df.time_s
        -df.rejected_j-df.ambient_loss_j-df.stored_j)
    critical = np.vstack([np.array(extrema), df[names].to_numpy()])
    battery_min, battery_max = float(critical[:, 0].min()), float(critical[:, 0].max())
    liquid = []
    for x in critical:
        f = dict(zip(names, x)); f.update(battery_heat_flows(p, b, x, e))
        liquid.extend(f[k] for k in liquid_keys if np.isfinite(f[k]))
    net = df.battery_heat_w+df.motor_heat_w+e["pump_heat_w"]+e["external_heat_w"]-df.radiator_w-df.housing_air_w-df.motor_air_w
    trap = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
    quadrature_error = float(trap(net, df.time_s)-df.stored_j.iloc[-1])
    return dict(data=df, equipment=e, equilibrium=battery_equilibrium(p, b),
                minimum_battery_c=battery_min, peak_battery_c=battery_max,
                peak_motor_c=float(critical[:, names.index("motor_c")].max()),
                minimum_coolant_c=float(min(liquid)), peak_coolant_c=float(max(liquid)),
                battery_band_met=bool(battery_min >= b.minimum_c and battery_max <= b.maximum_c),
                coolant_range_ok=bool(min(liquid) > 0 and max(liquid) <= p.coolant_limit_c),
                auxiliary_wh=e["auxiliary_w"]*p.duration_s/3600,
                balance_residual_j=float(df.balance_residual_j.abs().max()),
                independent_balance_error_j=quadrature_error,
                threshold_crossings_s={k: sorted(set(v)) for k, v in crossings.items()},
                parameters=asdict(p), battery_parameters=asdict(b), profile=profile)


def optimize_battery(p, b, grid_size=13):
    """Minimum shared-loop auxiliary power on a steady RPM grid.

    Enforces BOTH battery bounds, the motor upper bound and all liquid guards.
    Transient feasibility still needs a separate simulation.
    """
    p.validate(); b.validate()
    if grid_size < 2:
        raise ValueError("At least two speed values are required.")
    rows = []
    for pump in np.linspace(0, p.pump_ref_rpm, grid_size):
        for fan in np.linspace(0, p.fan_ref_rpm, grid_size):
            candidate = replace(p, pump_rpm=float(pump), fan_rpm=float(fan))
            eq = battery_equilibrium(candidate, b)
            e = plate_equipment(candidate, b)
            liquid_keys = ["coolant_c", "pump_out_c", "motor_out_c", "radiator_in_c", "radiator_out_c"]
            if b.plate_enabled:
                liquid_keys += ["plate_in_c", "plate_out_c"]
            liquid = [eq[k] for k in liquid_keys] if eq else []
            feasible = bool(eq and b.minimum_c <= eq["battery_c"] <= b.maximum_c
                            and eq["motor_c"] <= p.motor_limit_c
                            and min(liquid) > 0 and max(liquid) <= p.coolant_limit_c)
            rows.append(dict(pump_rpm=pump, fan_rpm=fan, auxiliary_w=e["auxiliary_w"],
                             battery_c=eq["battery_c"] if eq else np.nan,
                             motor_c=eq["motor_c"] if eq else np.nan, feasible=feasible))
    grid = pd.DataFrame(rows)
    feasible = grid[grid.feasible].sort_values(["auxiliary_w", "battery_c"])
    return grid, None if feasible.empty else feasible.iloc[0].to_dict()
