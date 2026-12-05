"""Run with: python -m streamlit run app.py"""

from dataclasses import asdict, replace
import json
from pathlib import Path
from uuid import uuid4

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from streamlit.components.v1 import declare_component

from car_view import show_car_view
from model import Parameters, equipment, optimize, simulate
from missions import MISSIONS, evaluate, mission_parameters
from visuals import comparison_plot
from hardware import hardware_rows, hose_velocities, PUMP_URL, FAN_URL
from battery_ui import render_battery_page

st.set_page_config(page_title="Formula SAE Thermal Management Lab", page_icon="\U0001F321", layout="wide")
st.markdown("""<style>
    .block-container {padding-top:3.5rem;max-width:1500px}
    </style>""", unsafe_allow_html=True)

if "base" not in st.session_state:
    st.session_state.base = asdict(Parameters())
    st.session_state.control_version = 0
    st.session_state.cases = {}
if "rpm_session" not in st.session_state:
    st.session_state.rpm_session = uuid4().hex

rpm_sliders = declare_component(
    "cooling_rpm", path=str(Path(__file__).with_name("car_view") / "rpm_controls"),
)


@st.cache_data(show_spinner=False, max_entries=64)
def cached_simulation(values, profile):
    return simulate(Parameters(**values), profile)


@st.cache_data(show_spinner=False)
def cached_optimization(values, size):
    return optimize(Parameters(**values), size)


def show_plot(fig):
    st.pyplot(fig, clear_figure=False)
    plt.close(fig)


def set_base(values):
    Parameters(**values).validate()
    st.session_state.base = values
    st.session_state.control_version += 1


def control_panel():
    base = Parameters(**st.session_state.base)
    version = st.session_state.control_version
    rpm_key = f"cooling_rpm_{version}"
    rpm_channel = f"formula-sae-rpm-{st.session_state.rpm_session}-{version}"
    speeds = st.session_state.get(rpm_key)
    if (isinstance(speeds, list) and len(speeds) == 2
            and all(type(value) in (int, float) for value in speeds)
            and 0 <= speeds[0] <= base.pump_ref_rpm and 0 <= speeds[1] <= base.fan_ref_rpm):
        base = replace(base, pump_rpm=float(speeds[0]), fan_rpm=float(speeds[1]))
        st.session_state.base = asdict(base)

    with st.sidebar:
        st.title("Operating controls")
        st.caption("CWA50 pump and 7.5-inch fan. Team-reported flow: 6 L/min. Speed, power and airflow curves are assumed.")
        rpm_sliders(
            speeds=[base.pump_rpm, base.fan_rpm], limits=[base.pump_ref_rpm, base.fan_ref_rpm],
            channel=rpm_channel, key=rpm_key,
        )
        with st.form(f"controls_{version}"):
            heat = st.number_input("Motor heat generation (W)", 0., 15000., base.heat_w, step=100.)
            ambient = st.number_input("Ambient air temperature (°C)", 0., 60., base.ambient_c, step=1.)
            area = st.number_input("Effective finned radiator area (m²)", 0.1, 12., base.radiator_area_m2, step=.1)
            profile = st.selectbox("Thermal load profile", ["Constant", "Load step", "Endurance"])
            duration = st.number_input("Simulation duration (s)", 60., 14400., base.duration_s, step=60.)
            submitted = st.form_submit_button("Apply and run", type="primary")
            with st.expander("Initial conditions and study limit"):
                initial_m = st.number_input("Initial motor temperature (°C)", 1., 180., base.initial_motor_c)
                initial_c = st.number_input("Initial coolant temperature (°C)", 1., 94., base.initial_coolant_c)
                limit = st.number_input("Assumed motor temperature limit (°C)", 30., 180., base.motor_limit_c)
            with st.expander("Airflow, ducting and shielding"):
                airflow = st.slider("Captured airflow factor", 0.2, 1.5, base.airflow_factor, step=.05)
                ram = st.number_input("Captured vehicle air speed (m/s)", 0., 30., base.ram_air_m_s)
                external = st.number_input("External heat pickup into loop (W)", 0., 3000., base.external_heat_w, step=50.)
                shielding = st.slider("Fraction of external heat blocked", 0., 1., base.shielding_fraction, step=.05)
            with st.expander("Hardware assumptions"):
                mass = st.number_input("Effective motor mass (kg)", 1., 150., base.motor_mass_kg)
                cp = st.number_input("Motor specific heat (J/kg K)", 100., 1500., base.motor_cp_j_kgk)
                coolant_mass = st.number_input("Coolant mass (kg)", .2, 30., base.coolant_mass_kg)
                water_cp = st.number_input("Coolant specific heat (J/kg K)", 1000., 5000., base.coolant_cp_j_kgk)
                flow = st.number_input("Coolant flow at reference pump RPM (L/min)", 1., 100., base.pump_ref_l_min)
                pump_power = st.number_input("Pump electrical power at reference RPM (W)", 0., 1000., base.pump_ref_power_w)
                air = st.number_input("Airflow at reference fan RPM (m³/s)", .01, 3., base.fan_ref_m3_s, step=.01)
                fan_power = st.number_input("Fan electrical power at reference RPM (W)", 0., 2000., base.fan_ref_power_w)
                jacket = st.number_input("Reference motor jacket UA (W/K)", 10., 2000., base.jacket_ua_ref_w_k)
                rad_ua = st.number_input("Reference radiator UA (W/K)", 10., 2000., base.radiator_ua_ref_w_k)
                st.caption(f"Reference speeds: pump {base.pump_ref_rpm:g} RPM, fan {base.fan_ref_rpm:g} RPM. Other constants are editable in the JSON configuration.")
        if submitted:
            new = replace(base, heat_w=heat,
                          ambient_c=ambient, radiator_area_m2=area, duration_s=duration,
                          initial_motor_c=initial_m, initial_coolant_c=initial_c,
                          motor_limit_c=limit, airflow_factor=airflow,
                          ram_air_m_s=ram, external_heat_w=external,
                          shielding_fraction=shielding, motor_mass_kg=mass,
                          motor_cp_j_kgk=cp, coolant_mass_kg=coolant_mass,
                          coolant_cp_j_kgk=water_cp, pump_ref_l_min=flow,
                          pump_ref_power_w=pump_power, fan_ref_m3_s=air,
                          fan_ref_power_w=fan_power, jacket_ua_ref_w_k=jacket,
                          radiator_ua_ref_w_k=rad_ua)
            st.session_state.base = asdict(new.validate())
        if st.button("Reset all controls"):
            set_base(asdict(Parameters()))
            st.rerun()
        upload = st.file_uploader("Import motor-loop parameter JSON", type="json")
        if upload is not None and st.button("Apply imported configuration"):
            try:
                # Streamlit's float-valued controls also need float defaults.
                values = json.load(upload, parse_int=float)
                if not isinstance(values, dict):
                    raise ValueError("Expected a JSON object.")
                new = replace(Parameters(), **values).validate()
                # Keep imported values compatible with the visible control ranges.
                bounds = {
                    "ambient_c": (0, 60), "duration_s": (60, 14400),
                    "initial_coolant_c": (1, 94), "initial_motor_c": (1, 180),
                    "radiator_area_m2": (.1, 12), "motor_limit_c": (30, 180),
                    "heat_w": (0, 15000), "airflow_factor": (.2, 1.5),
                    "ram_air_m_s": (0, 30), "external_heat_w": (0, 3000),
                    "motor_mass_kg": (1, 150), "motor_cp_j_kgk": (100, 1500),
                    "coolant_mass_kg": (.2, 30), "coolant_cp_j_kgk": (1000, 5000),
                    "pump_ref_l_min": (1, 100), "pump_ref_power_w": (0, 1000),
                    "fan_ref_m3_s": (.01, 3), "fan_ref_power_w": (0, 2000),
                    "jacket_ua_ref_w_k": (10, 2000), "radiator_ua_ref_w_k": (10, 2000),
                }
                for field, (low, high) in bounds.items():
                    if not low <= getattr(new, field) <= high:
                        raise ValueError(f"{field} exceeds the interface range {low} to {high}.")
                set_base(asdict(new))
                st.rerun()
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                st.error(str(exc))
    return Parameters(**st.session_state.base), profile, rpm_channel


p, profile, rpm_channel = control_panel()
st.title("Formula SAE Thermal Management Lab")
st.caption("Transient motor cooling and an optional accumulator housing plate")
page = st.radio("Main menu", ["Laboratory", "Accumulator", "Compare cases", "Optimize", "Missions", "Model and sources"],
                horizontal=True, label_visibility="collapsed")


def indicators(r, params):
    a, b, c, d = st.columns(4)
    a.metric("Peak motor temperature", f"{r['peak_motor_c']:.1f} °C")
    b.metric("Temperature margin", f"{params.motor_limit_c-r['peak_motor_c']:.1f} K")
    c.metric("Pump + fan power", f"{r['equipment']['auxiliary_w']:.1f} W")
    d.metric("Auxiliary energy", f"{r['auxiliary_wh']:.2f} Wh")
    if not r["coolant_range_ok"]:
        st.warning("Coolant left the assumed single-phase model range (above 0 °C and at most the configured upper guard). Treat this case as outside the model's validity.")


if page == "Accumulator":
    render_battery_page(p, profile, rpm_channel=rpm_channel)

elif page == "Laboratory":
    result = cached_simulation(asdict(p), profile)
    show_car_view(p, result, rpm_channel=rpm_channel)
    indicators(result, p)
    left, right = st.columns(2)
    with left:
        eq = result["equilibrium"]
        st.subheader("Steady-state prediction")
        st.caption("Uses the base heat input, even when the transient profile varies.")
        if eq:
            st.write(f"Motor: **{eq['motor_c']:.1f} °C**; mixed coolant: **{eq['coolant_c']:.1f} °C**")
            st.write(f"Radiator rejection: **{eq['radiator_w']:.0f} W**")
            st.write(f"Direct motor-to-air heat loss: **{eq['motor_air_w']:.0f} W**")
            st.write(f"Whole-loop energy residual: **{eq['balance_w']:.2e} W**")
            if eq["motor_c"] > p.motor_limit_c:
                st.warning("The constant-load equilibrium exceeds the assumed motor limit.")
        else:
            st.warning("No unique whole-loop equilibrium exists for these settings. A stopped pump disconnects the lumped coolant node.")
    with right:
        st.subheader("Conservation check")
        st.write(f"Integrated energy-ledger residual: **{result['balance_residual_j']:.3e} J**")
        st.write(f"Independent sampled balance error: **{result['independent_balance_error_pct']:.5f}%**")
        st.write(f"Coolant circulation: **{result['equipment']['flow_l_min']:.2f} L/min**")
        st.write("Mass accumulation: **0 kg/s**, from equal inlet/outlet flow and the no-leak assumption.")
    name = st.text_input("Case name", value=f"Case {len(st.session_state.cases)+1}")
    if st.button("Save current case for comparison"):
        if len(st.session_state.cases) >= 8 and name not in st.session_state.cases:
            st.warning("Keep at most eight cases. Clear saved cases to begin again.")
        elif not name.strip():
            st.warning("Enter a case name.")
        else:
            st.session_state.cases[name.strip()] = result
            st.success("Case saved. Open Compare cases.")
    a, b = st.columns(2)
    a.download_button("Download time-history CSV", result["data"].to_csv(index=False), "motor_history.csv", "text/csv")
    b.download_button("Download parameter JSON", json.dumps(asdict(p), indent=2), "parameters.json", "application/json")

elif page == "Compare cases":
    cases = st.session_state.cases
    if len(cases) < 2:
        st.info("Save at least two cases from Laboratory after changing the operating controls.")
    else:
        show_plot(comparison_plot(cases))
        rows = []
        for name, r in cases.items():
            v = r["parameters"]
            rows.append({"Case": name, "Pump RPM": v["pump_rpm"], "Fan RPM": v["fan_rpm"],
                         "Ambient (°C)": v["ambient_c"], "Heat (W)": v["heat_w"],
                         "Area (m²)": v["radiator_area_m2"], "Peak motor (°C)": r["peak_motor_c"],
                         "Auxiliary (Wh)": r["auxiliary_wh"], "Profile": r["profile"]})
        table = pd.DataFrame(rows)
        st.dataframe(table, hide_index=True)
        st.download_button("Download comparison CSV", table.to_csv(index=False), "case_comparison.csv")
    if st.button("Clear saved cases"):
        st.session_state.cases = {}
        st.rerun()

elif page == "Optimize":
    st.subheader("Find low-power steady operating settings")
    st.write("The search holds radiator size, thermal load, ambient conditions and hardware assumptions fixed. It minimizes pump plus fan electrical power subject to motor and coolant temperature constraints.")
    size = st.select_slider("Speeds per item", [13, 25, 49], value=25)
    if st.button("Search RPM combinations", type="primary"):
        with st.spinner("Evaluating steady operating points..."):
            grid, best = cached_optimization(asdict(p), size)
        st.session_state.optimization = (asdict(p), grid, best, size)
    if "optimization" in st.session_state:
        original, grid, best, used_size = st.session_state.optimization
        if original != asdict(p):
            st.warning("Controls changed after this search. Run the search again for current settings.")
        st.caption(f"{used_size**2} grid points. Best feasible grid point, not a continuous optimum.")
        if best:
            st.success(f"Pump {best['pump_rpm']:.0f} RPM, fan {best['fan_rpm']:.0f} RPM: {best['auxiliary_w']:.1f} W auxiliary power and {best['motor_c']:.1f} °C motor equilibrium.")
            proposed = replace(Parameters(**original), pump_rpm=best["pump_rpm"], fan_rpm=best["fan_rpm"])
            st.caption("Check this configuration in transient mode as well, especially for changing loads.")
            if st.button("Use these pump and fan settings"):
                set_base(asdict(proposed))
                st.rerun()
        else:
            st.error("No grid point satisfies both temperature constraints. Change the load, radiator area, ambient condition or equipment assumptions.")
        fig, ax = plt.subplots(figsize=(8, 4.2), layout="constrained")
        valid = grid.dropna(subset=["motor_c"])
        pts = ax.scatter(valid.pump_rpm, valid.fan_rpm, c=valid.motor_c,
                         cmap="coolwarm", s=25)
        fig.colorbar(pts, ax=ax, label="Motor equilibrium (°C)")
        if best:
            ax.scatter([best["pump_rpm"]], [best["fan_rpm"]], marker="*", s=230,
                       color="#0B2537", label="Best feasible grid point")
            ax.legend()
        ax.set(xlabel="Pump RPM", ylabel="Fan RPM", title="Operating-point temperature map")
        show_plot(fig)
        st.download_button("Download complete search CSV", grid.to_csv(index=False), "optimization_grid.csv")

elif page == "Missions":
    name = st.selectbox("Mission", list(MISSIONS))
    st.write(MISSIONS[name]["description"])
    st.caption("The mission sets the load, ambient temperature, duration, initial temperatures and limits. Use the sidebar to tune the pump, fan and cooling hardware.")
    if st.button("Run mission", type="primary"):
        mp = mission_parameters(p, name)
        r = cached_simulation(asdict(mp), MISSIONS[name]["profile"])
        st.session_state.mission_run = (name, asdict(mp), r)
    if "mission_run" in st.session_state:
        run_name, values, r = st.session_state.mission_run
        mp = Parameters(**values)
        if run_name != name or values != asdict(mission_parameters(p, name)):
            st.warning("These are the previous mission results. Run the selected mission again to use current controls.")
        indicators(r, mp)
        outcome = evaluate(r, run_name)
        (st.success if outcome["Mission passed"] else st.warning)("Mission passed" if outcome["Mission passed"] else "Targets not all met. Adjust operating settings and try again.")
        show_car_view(mp, r)
        with st.expander("Mission checks"):
            st.json(outcome)
        st.download_button("Download mission history", r["data"].to_csv(index=False), "mission_history.csv")

else:
    st.subheader("Reported hardware and evidence")
    st.dataframe(pd.DataFrame(hardware_rows()), hide_index=True)
    st.markdown(f"[Pump product listing]({PUMP_URL}) · [Fan product link]({FAN_URL})")
    st.write("The 6 L/min installed average already includes component pressure losses. The baseline produces that flow at an assumed 3,000 pump RPM, which has not been measured. The 6,000 RPM / 12 L/min model reference is an extrapolation, not the CWA50 nameplate or a verified speed-flow curve. PWM duty cycle is not automatically the same fraction as speed or flow.")
    st.write("The listed pump electrical reference is 12.5 V × 6.5 A = 81.25 W. This is separate from the uncalibrated 80 W model reference. Fan power, speed and airflow could not be verified from the supplied page; the 120 W, 4,500 RPM and 0.25 m³/s defaults remain assumptions.")
    st.write("The accumulator has no dedicated active or passive cooling. Its modules have plastic layers, Ultem segments and an aluminum chassis. These can exchange heat naturally, but the current configuration has no thermal connection to the motor coolant loop. Accumulator mode compares it with a proposed water plate touching the aluminum housing in the shared motor loop. The team supplies a 24–60 °C battery band.")
    st.dataframe(pd.DataFrame(hose_velocities()), hide_index=True)
    st.caption("Hose velocities assume the entire 6 L/min crosses each segment. Actual branch flows are unknown. Hose lengths, fittings and component curves are needed for a hydraulic pressure-loss model. A 7.5-inch fan diameter does not determine radiator finned area.")
    st.subheader("Physical model and assumptions")
    st.write("The modeled loop is a mixed reservoir, pump, motor coolant jacket and radiator in series. The motor and bulk coolant store energy. Heat exchangers are quasi-steady. The actual motor jacket geometry still needs confirmation.")
    st.latex(r"C_m\frac{dT_m}{dt}=\dot Q_{loss}-\dot Q_j-G_a(T_m-T_a)")
    st.latex(r"C_c\frac{dT_c}{dt}=\dot Q_j+f_pP_p+\dot Q_{ext}-\dot Q_r")
    st.write("The radiator uses crossflow effectiveness-NTU with finite air and water heat-capacity rates. The jacket uses an isothermal-wall effectiveness model. Fan and pump electrical power follow assumed cubic speed laws. Heat-transfer coefficients use declared empirical scaling assumptions.")
    st.write("All coolant storage is assigned to the mixed reservoir. No phase change, leakage, hydraulic transients, winding hot spots, thermosiphon flow or CFD is modeled. Zero pump speed removes forced coolant transport. Fan-off heat rejection uses an assumed natural-convection coefficient.")
    st.write("The airflow factor is a scenario input for ducting or shrouds. Shielding reduces a specified external heat pickup. These are sensitivity studies, not measured retrofit improvements. Radiator area means effective finned area, not frontal area. The area sweep keeps flow resistance fixed.")
    st.write("Motor temperatures represent an average thermal node, not a winding sensor. The default limit is not manufacturer-approved. Initial conditions, limits and parameter sources must be reviewed before interpreting vehicle performance.")
    st.subheader("Sources")
    st.markdown("- [MathWorks: Electric Vehicle Thermal Management](https://www.mathworks.com/help/hydro/ug/sscfluids_ev_thermal_management.html)\n- [MathWorks: Effectiveness-NTU Heat Transfer](https://www.mathworks.com/help/hydro/ref/entuheattransfer.html)\n- [KSB: Pump Affinity Laws](https://www.ksb.com/en-global/centrifugal-pump-lexicon/article/affinity-laws-1115682)\n- [SciPy: solve_ivp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html)")
    st.subheader("Current configuration")
    st.json(asdict(p))
