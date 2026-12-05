"""Wire the thermal solver's sampled history into the browser-based car view."""

from inspect import signature
import json
from math import isfinite
from pathlib import Path
from string import Template


ASSETS = Path(__file__).with_name("car_view")
LOOP_FIELDS = (
    "time_s", "motor_c", "coolant_c", "pump_out_c", "motor_out_c",
    "radiator_in_c", "radiator_out_c", "jacket_w", "radiator_w", "auxiliary_j",
)
PLATE_FIELDS = ("plate_c", "plate_in_c", "plate_out_c", "plate_to_coolant_w")


def finite_values(values):
    """Encode unavailable stopped-flow ports as JSON null."""
    return [value if isfinite(value) else None for value in map(float, values)]


def car_view_data(params, result, battery=None, comparison=None):
    """Retain both rows at a load step so playback can show the jump in heat input."""
    data = result["data"]
    equipment = result["equipment"]
    samples = {field: finite_values(data[field]) for field in LOOP_FIELDS}
    motor_heat = "heat_w" if battery is None else "motor_heat_w"
    samples["motor_heat_w"] = finite_values(data[motor_heat])

    battery_band = None
    plate = "off"
    if battery is not None:
        battery_band = [battery.minimum_c, battery.maximum_c]
        fields = ("battery_c", "housing_c", "battery_to_housing_w")
        if battery.plate_enabled:
            plate = "before" if battery.plate_position == "Before motor" else "after"
            fields += PLATE_FIELDS
        samples.update({field: finite_values(data[field]) for field in fields})
        if comparison is not None:
            samples["paired_battery_c"] = finite_values(comparison["data"]["battery_c"])

    # Split the same captured-flow expression used by model.equipment into its
    # ram-air and fan contributions for the readout. The model supplies the total.
    ram_air = params.airflow_factor * params.ram_air_m_s * params.radiator_frontal_m2
    return {
        "samples": samples,
        "duration_s": params.duration_s,
        "profile": result["profile"],
        "motor_limit_c": params.motor_limit_c,
        "coolant_limit_c": params.coolant_limit_c,
        "battery_band_c": battery_band,
        "plate": plate,
        "ambient_c": params.ambient_c,
        "radiator_area_m2": params.radiator_area_m2,
        "airflow_factor": params.airflow_factor,
        "external_heat_w": equipment["external_heat_w"],
        "flow_l_min": equipment["flow_l_min"],
        "air_m3_s": equipment["air_m3_s"],
        "ram_air_m_s": params.ram_air_m_s,
        "ram_air_m3_s": ram_air,
        "pump_rpm": params.pump_rpm,
        "fan_rpm": params.fan_rpm,
        "fan_speed_ratio": params.fan_rpm / params.fan_ref_rpm,
        "pump_w": equipment["pump_w"],
        "fan_w": equipment["fan_w"],
        "auxiliary_w": equipment["auxiliary_w"],
    }


def car_assets():
    # Read the current assets on each run so a Cloud update can replace them in place.
    return (
        Template((ASSETS / "scene.html").read_text(encoding="utf-8")),
        (ASSETS / "scene.css").read_text(encoding="utf-8"),
        (ASSETS / "scene.js").read_text(encoding="utf-8"),
        (ASSETS / "component_views.html").read_text(encoding="utf-8"),
    )


def car_view_html(params, result, battery=None, comparison=None, *, loop_preview=False, rpm_channel=None):
    template, css, javascript, component_views = car_assets()
    data = car_view_data(params, result, battery, comparison)
    data["loop_preview"] = loop_preview
    if rpm_channel:
        data["rpm_controls"] = {
            "channel": rpm_channel,
            "pump_ref_rpm": params.pump_ref_rpm,
            "pump_ref_l_min": params.pump_ref_l_min,
            "pump_ref_power_w": params.pump_ref_power_w,
            "fan_ref_rpm": params.fan_ref_rpm,
            "fan_ref_captured_m3_s": params.airflow_factor * params.fan_ref_m3_s,
            "fan_ref_power_w": params.fan_ref_power_w,
        }
    # The embed executes only bundled code. Inert JSON carries the run data.
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.substitute(css=css, javascript=javascript, payload=payload, component_views=component_views)


def show_car_view(params, result, battery=None, comparison=None, *, rpm_channel=None):
    import streamlit as st

    html = car_view_html(
        params, result, battery, comparison,
        loop_preview=st.query_params.get("preview") == "1", rpm_channel=rpm_channel,
    )
    embed = getattr(st, "iframe", None)
    if embed is None:
        from streamlit.components.v1 import html as embed_legacy

        embed_legacy(html, height=890, scrolling=True)
        return

    options = {"height": "content"}
    if "alt" in signature(embed).parameters:
        options["alt"] = "Formula SAE cutaway with heat transfer, component inspection and temperature playback"
    embed(html, **options)
