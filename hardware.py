"""Team-reported hardware facts, distinguished from uncalibrated model inputs."""

from math import pi

PUMP_URL = "https://store.evtv.me/products/pierburgpump"
FAN_URL = "https://www.amazon.com/dp/B0CHJTSWHV"
MANUFACTURER_URL = ("https://www.rheinmetall.com/en/media/news-watch/news/2018/"
                    "2018-01-30_advancing-further-towards-new-driveline-technologies")
INSTALLED_FLOW_L_MIN = 6.0
HOSE_IDS_INCH = (0.5, 0.75, 1.0)
BATTERY_MINIMUM_C = 24.0
BATTERY_MAXIMUM_C = 60.0


def hardware_rows():
    return [
        {"Item": "Coolant pump", "Information": "Pierburg CWA50",
         "Evidence": "Team identification; EVTV listing"},
        {"Item": "Radiator fan", "Information": '7.5-inch electric fan, ASIN B0CHJTSWHV',
         "Evidence": "Team identification; linked Amazon listing not independently readable"},
        {"Item": "Installed coolant flow", "Information": "6 L/min after component pressure losses",
         "Evidence": "Team-reported average; pump RPM/PWM and measurement method unspecified"},
        {"Item": "Hoses", "Information": 'Yarn-reinforced high-temperature coolant hose; 0.5, 0.75 and 1.0 inch ID',
         "Evidence": "Team report; lengths, fittings and branch layout unspecified"},
        {"Item": "Accumulator", "Information": "No dedicated active/passive cooling; plastic around modules, Ultem segments, aluminum chassis",
         "Evidence": "Team report; outside the motor coolant loop"},
        {"Item": "Battery operating band", "Information": "24–60 °C",
         "Evidence": "Team-supplied limits; cell datasheet not independently supplied"},
        {"Item": "Proposed accumulator retrofit", "Information": "Water plate contacting aluminum housing in the shared motor loop",
         "Evidence": "Proposed configuration, not currently installed"},
        {"Item": "Pump supplier electrical reference", "Information": "12.5 V and 6.5 A, equivalent to 81.25 W",
         "Evidence": "EVTV listing; not measured installed power or an RPM-dependent curve"},
        {"Item": "Pump supplier free-flow reference", "Information": "30 L/min free flow",
         "Evidence": "EVTV listing; not the installed-loop flow"},
        {"Item": "Fan power, RPM and airflow", "Information": "Unconfirmed",
         "Evidence": "Keep numerical defaults as assumptions until a label/datasheet is supplied"},
    ]


def hose_velocities(flow_l_min=INSTALLED_FLOW_L_MIN):
    """Conditional segment velocities, if the entire specified flow crosses each ID.

    This does not establish the actual series/parallel routing or pressure loss.
    """
    if flow_l_min < 0:
        raise ValueError("Flow must be nonnegative.")
    q_m3_s = flow_l_min / 60000.0
    return [{"Hose ID (inch)": d, "Hose ID (mm)": d * 25.4,
             "Velocity at full specified flow (m/s)": q_m3_s / (pi * (d * .0254) ** 2 / 4)}
            for d in HOSE_IDS_INCH]
