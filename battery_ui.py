"""Streamlit controls and comparison plots for the proposed accumulator plate."""
from dataclasses import asdict, replace
import json

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from battery_visuals import battery_network_plot
from car_view import show_car_view

from battery_model import (BatteryParameters, optimize_battery, plate_equipment,
                           simulate_battery)


@st.cache_data(show_spinner=False, max_entries=64)
def cached_battery(parameters, battery_values, profile):
    from model import Parameters
    return simulate_battery(Parameters(**parameters), BatteryParameters(**battery_values), profile)


@st.cache_data(show_spinner=False)
def cached_battery_optimization(parameters, battery_values, size):
    from model import Parameters
    return optimize_battery(Parameters(**parameters), BatteryParameters(**battery_values), size)



def render_battery_page(p, profile, *, rpm_channel=None):
    st.subheader("Accumulator: optional cooling plate on the aluminum housing")
    st.write("The current accumulator has plastic around its modules and Ultem segments, with no dedicated cooling. The proposed plate contacts the outside of the aluminum housing and joins the existing motor coolant loop.")
    st.info("Battery operating band supplied by the team: 24–60 °C. The model checks the entire transient against both bounds. It includes no heater, thermostat or automatic pump/fan control.")
    st.caption("Sidebar pump, fan, ambient, radiator area, duration and coolant settings apply to the shared loop. The motor heat setting remains motor losses. The chosen load profile scales both motor and battery heat by the same factors.")
    with st.expander("Accumulator controls"), st.form("battery_controls"):
        left, right = st.columns(2)
        with left:
            enabled = st.selectbox("Accumulator cooling configuration", ["Proposed housing-contact plate", "Current accumulator: no plate"]) == "Proposed housing-contact plate"
            position = st.selectbox("Proposed plate position in motor loop", ["Before motor", "After motor"])
            heat = st.number_input("Battery heat generation (W, assumed)", 0., 10000., 600., step=50.)
            initial = st.number_input("Initial battery temperature (°C)", -20., 100., 30.)
            initial_h = st.number_input("Initial housing temperature (°C)", -20., 100., 30.)
            initial_p = st.number_input("Initial plate temperature (°C, when fitted)", -20., 100., 25.)
        with right:
            r_internal = st.number_input("Effective modules-to-housing resistance (K/W, assumed)", .001, 10., .04, step=.005, format="%.4f")
            area = st.number_input("Plate contact area (m², assumed)", .01, 3., .2, step=.01)
            contact_h = st.number_input("Housing-to-plate contact coefficient (W/m² K, assumed)", 10., 20000., 1000., step=100.)
            plate_u = st.number_input("Reference plate-to-coolant U (W/m² K, assumed)", 10., 10000., 1000., step=100.)
            natural_g = st.number_input("Housing-to-ambient conductance (W/K, assumed)", 0., 100., 2., step=.5)
        with st.expander("Thermal storage and aluminum wall assumptions"):
            a, c, d = st.columns(3)
            mass = a.number_input("Battery effective mass (kg)", 1., 300., 45.)
            cp = a.number_input("Battery specific heat (J/kg K)", 100., 3000., 900.)
            hmass = c.number_input("Housing effective mass (kg)", .1, 100., 8.)
            hcp = c.number_input("Housing specific heat (J/kg K)", 100., 2000., 900.)
            pmass = d.number_input("Plate mass (kg)", .1, 100., 2.)
            pcp = d.number_input("Plate specific heat (J/kg K)", 100., 2000., 900.)
            thickness = a.number_input("Aluminum wall thickness (mm)", .1, 25., 3., step=.5)
            conductivity = c.number_input("Aluminum conductivity (W/m K)", 1., 400., 167.)
        compare = st.checkbox("Compare with the other plate configuration at identical pump/fan settings", value=True)
        st.form_submit_button("Apply accumulator settings and run", type="primary")
    b = BatteryParameters(plate_enabled=enabled, plate_position=position, heat_w=heat,
        mass_kg=mass, cp_j_kgk=cp, housing_mass_kg=hmass, housing_cp_j_kgk=hcp,
        internal_resistance_k_w=r_internal, housing_air_g_w_k=natural_g,
        plate_area_m2=area, contact_h_w_m2k=contact_h, plate_u_ref_w_m2k=plate_u,
        plate_mass_kg=pmass, plate_cp_j_kgk=pcp, housing_thickness_m=thickness/1000,
        housing_k_w_mk=conductivity, initial_battery_c=initial,
        initial_housing_c=initial_h, initial_plate_c=initial_p)
    result = cached_battery(asdict(p), asdict(b), profile)
    other = cached_battery(asdict(p), asdict(replace(b, plate_enabled=not enabled)), profile) if compare else None
    a, c, d, f = st.columns(4)
    a.metric("Battery maximum", f"{result['peak_battery_c']:.2f} °C")
    c.metric("Battery minimum", f"{result['minimum_battery_c']:.2f} °C")
    d.metric("Shared pump + fan", f"{result['equipment']['auxiliary_w']:.2f} W")
    f.metric("Shared auxiliary energy", f"{result['auxiliary_wh']:.2f} Wh")
    if result["battery_band_met"]:
        st.success("The modeled bulk battery temperature stays within 24–60 °C for this run.")
    else:
        if result["peak_battery_c"] > b.maximum_c:
            st.warning("The modeled battery exceeds 60 °C. A housing-contact plate may be insufficient when the internal thermal resistance or shared coolant temperature is high.")
        if result["minimum_battery_c"] < b.minimum_c:
            st.warning("The modeled battery falls below 24 °C, including its initial condition. This cooling-only model has no heater or low-temperature controller.")
    if not result["coolant_range_ok"]:
        st.error("Coolant leaves the assumed single-phase range. Treat predictions for this case as outside the model's validity.")
    if result["peak_motor_c"] > p.motor_limit_c:
        st.warning(f"The shared loop also exceeds its assumed motor limit of {p.motor_limit_c:g} °C.")
    if b.plate_enabled and result["data"].plate_to_coolant_w.min() < -1e-6:
        st.caption("Negative plate-to-coolant heat flow occurs during this run: warm coolant heats the plate during those intervals.")
    show_car_view(p, result, battery=b, comparison=other, rpm_channel=rpm_channel)
    with st.expander("Show battery heat path and proposed plumbing"):
        network = battery_network_plot(b); st.pyplot(network); plt.close(network)
    if compare:
        def summary(label, r):
            return {"Configuration": label, "Battery max (°C)": r["peak_battery_c"],
                    "Battery min (°C)": r["minimum_battery_c"], "24–60 °C band met": r["battery_band_met"],
                    "Motor max (°C)": r["peak_motor_c"], "Shared auxiliary (Wh)": r["auxiliary_wh"]}
        rows = [summary("Plate on" if enabled else "Plate off", result),
                summary("Plate off" if enabled else "Plate on", other)]
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.download_button("Download plate comparison CSV", pd.DataFrame(rows).to_csv(index=False), "battery_plate_comparison.csv")
    eq = result["equilibrium"]
    a, c = st.columns(2)
    with a:
        st.subheader("Constant-load equilibrium")
        st.caption("Uses the base heat loads, even when the transient profile varies.")
        if eq:
            st.write(f"Battery: **{eq['battery_c']:.2f} °C**; housing: **{eq['housing_c']:.2f} °C**")
            st.write(f"Motor: **{eq['motor_c']:.2f} °C**; mixed coolant: **{eq['coolant_c']:.2f} °C**")
            st.write(f"Heat from plate to coolant: **{eq['plate_to_coolant_w']:.1f} W**")
            st.write(f"Total radiator rejection: **{eq['radiator_w']:.1f} W**")
            if not b.minimum_c <= eq["battery_c"] <= b.maximum_c:
                st.warning("The long-term battery equilibrium is outside 24–60 °C, even if the shorter run stays within range.")
        else:
            st.write("No unique whole-system equilibrium exists for these settings.")
    with c:
        st.subheader("Heat path and conservation")
        st.write("Battery modules transfer heat through an effective internal resistance to the housing, across the contact interface into the plate, then into circulating water. Housing-to-air exchange represents natural heat transfer without dedicated air cooling.")
        st.write(f"Assumed internal resistance: **{b.internal_resistance_k_w:.4f} K/W**")
        st.write(f"Contact plus wall resistance: **{result['equipment']['contact_resistance_k_w']:.5f} K/W**")
        st.write(f"Integrated total energy residual: **{result['balance_residual_j']:.2e} J**")
    st.caption("Current installed flow of 6 L/min predates the proposed plate. The shared-loop flow is held at its assumed speed mapping for this sensitivity study. Added plate pressure loss could reduce actual flow. Total shared auxiliary energy includes motor cooling in both comparisons, with no separate plate power assumed.")
    st.caption("The model treats modules and housing as uniform temperature nodes. Plastic/Ultem dimensions, contact quality and cell hot spots remain unresolved. The 24–60 °C band comes from the team and has not been independently matched to a cell datasheet.")
    a, c = st.columns(2)
    a.download_button("Download accumulator time history", result["data"].to_csv(index=False), "accumulator_history.csv")
    c.download_button("Download complete accumulator parameters", json.dumps({"motor_loop": asdict(p), "battery": asdict(b), "profile": profile}, indent=2), "accumulator_parameters.json", "application/json")
    st.subheader("Find shared-loop speeds satisfying both battery bounds")
    size = st.select_slider("Shared-loop optimization grid", [13, 25], value=13)
    if st.button("Search accumulator + motor operating points"):
        grid, best = cached_battery_optimization(asdict(p), asdict(b), size)
        st.session_state.battery_search = (asdict(p), asdict(b), size, grid, best)
    if "battery_search" in st.session_state:
        old_p, old_b, used_size, grid, best = st.session_state.battery_search
        if old_p != asdict(p) or old_b != asdict(b):
            st.warning("Settings changed after this search. Search again for current settings.")
        st.caption(f"{used_size**2} steady grid points, checking battery 24–60 °C, the assumed motor limit and coolant guard. Check the transient separately before accepting a setting.")
        if best:
            st.write(f"Best feasible grid point: pump **{best['pump_rpm']:.0f} RPM**, fan **{best['fan_rpm']:.0f} RPM**, **{best['auxiliary_w']:.2f} W** shared auxiliary power and **{best['battery_c']:.2f} °C** battery equilibrium.")
        else:
            st.warning("No grid point satisfies all thermal constraints. More pump/fan speed alone may not overcome internal insulation or warm ambient air.")
        st.download_button("Download accumulator operating-point grid", grid.to_csv(index=False), "accumulator_optimization.csv")
