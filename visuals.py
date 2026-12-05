"""Equipment illustration and Matplotlib charts shared by the app and report."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BLUE, RED, GREEN = "#177EAB", "#D55945", "#178577"


def circuit_html(p, equipment, row, moving=True):
    """Self-contained SVG animation. Arrows show flow, not measured velocity."""
    flow = equipment["flow_l_min"]
    liquid_motion = "running" if moving and flow > 0 else "paused"
    fan_motion = "running" if moving and p.fan_rpm > 0 else "paused"
    fan_period = max(0.3, 2.0 - 1.5 * p.fan_rpm / p.fan_ref_rpm)
    return f'''<!doctype html><html><head><style>
    body{{margin:0;background:#f5f8fa;font-family:Arial,sans-serif;color:#153447}}
    .flow{{stroke-dasharray:12 10;animation:flow 1.4s linear infinite;
           animation-play-state:{liquid_motion}}}
    .fan{{transform-box:fill-box;transform-origin:center;
          animation:spin {fan_period}s linear infinite;animation-play-state:{fan_motion}}}
    @keyframes flow{{to{{stroke-dashoffset:-44}}}}
    @keyframes spin{{to{{transform:rotate(360deg)}}}}
    text{{fill:#153447;font-size:16px}} .small{{font-size:13px;fill:#536b78}}
    </style></head><body>
    <svg viewBox="0 0 1000 260" width="100%" role="img" aria-label="Motor coolant loop">
    <defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3"
    orient="auto"><path d="M0,0 L6,3 L0,6" fill="none" stroke="#177EAB"/></marker></defs>
    <path d="M180 120 H410" stroke="#177EAB" stroke-width="7" fill="none"/>
    <path d="M590 120 H785" stroke="#D55945" stroke-width="7" fill="none"/>
    <path d="M865 170 V225 H100 V170" stroke="#177EAB" stroke-width="7" fill="none"/>
    <path class="flow" d="M180 120 H395 M600 120 H770 M865 180 V225 H100 V180"
    stroke="white" stroke-width="2" fill="none"/>
    <rect x="40" y="75" width="150" height="100" rx="14" fill="#DBEAF1" stroke="#177EAB"/>
    <circle cx="115" cy="112" r="22" fill="white" stroke="#177EAB" stroke-width="3"/>
    <path d="M105 100 L130 112 L105 124 Z" fill="#177EAB"/>
    <text x="115" y="155" text-anchor="middle">Pump / reservoir</text>
    <rect x="410" y="65" width="180" height="120" rx="20" fill="#F7E3DD" stroke="#D55945"/>
    <text x="500" y="105" text-anchor="middle">Electric motor</text>
    <text x="500" y="135" text-anchor="middle" style="font-size:24px">{row['motor_c']:.1f} °C</text>
    <text class="small" x="500" y="162" text-anchor="middle">Jacket heat: {row['jacket_w']:.0f} W</text>
    <rect x="785" y="65" width="160" height="120" rx="8" fill="#DBEAF1" stroke="#177EAB"/>
    <g stroke="#8EB3C6" stroke-width="3">
    {''.join(f'<path d="M{x} 75 V175"/>' for x in range(800,940,12))}</g>
    <g class="fan" fill="#177EAB" opacity="0.8">
    <ellipse cx="865" cy="102" rx="10" ry="22"/><ellipse cx="885" cy="124" rx="22" ry="10"/>
    <ellipse cx="865" cy="146" rx="10" ry="22"/><ellipse cx="845" cy="124" rx="22" ry="10"/></g>
    <text x="865" y="48" text-anchor="middle">Radiator + fan</text>
    <text class="small" x="300" y="100" text-anchor="middle">{flow:.1f} L/min</text>
    <text class="small" x="690" y="100" text-anchor="middle">Hot coolant</text>
    <text class="small" x="480" y="250" text-anchor="middle">Mixed coolant: {row['coolant_c']:.1f} °C | Ambient: {p.ambient_c:.1f} °C</text>
    </svg></body></html>'''


def temperature_plot(result, p, title="Temperature response"):
    df = result["data"]
    fig, ax = plt.subplots(figsize=(8.5, 4.2), layout="constrained")
    ax.plot(df.time_s / 60, df.motor_c, color=RED, lw=2.4, label="Motor average")
    ax.plot(df.time_s / 60, df.coolant_c, color=BLUE, lw=2.2, label="Mixed coolant")
    ax.axhline(p.motor_limit_c, color="#7B2639", ls="--", label="Assumed motor limit")
    ax.axhline(p.ambient_c, color="#667680", ls=":", label="Ambient")
    ax.set(xlabel="Time (min)", ylabel="Temperature (°C)", title=title)
    ax.grid(alpha=.2)
    ax.legend(frameon=False, fontsize=9, ncol=2)
    return fig


def sweep_plot(df, x, xlabel, title):
    fig, ax = plt.subplots(figsize=(8.5, 4.2), layout="constrained")
    valid = df.within_model_range if "within_model_range" in df else np.ones(len(df), dtype=bool)
    # Keep invalid extrapolations in the CSV for diagnosis, not as valid curves.
    ax.plot(df[x], df.motor_c.where(valid), "o-", color=RED, lw=2, label="Motor equilibrium")
    ax.plot(df[x], df.coolant_c.where(valid), "s-", color=BLUE, lw=2, label="Coolant equilibrium")
    ax.set(xlabel=xlabel, ylabel="Equilibrium temperature (°C)", title=title)
    ax.grid(alpha=.2)
    ax.legend(frameon=False)
    return fig


def comparison_plot(cases):
    fig, ax = plt.subplots(figsize=(8.5, 4.2), layout="constrained")
    for name, result in cases.items():
        df = result["data"]
        ax.plot(df.time_s / 60, df.motor_c, label=name, lw=2)
    ax.set(xlabel="Time (min)", ylabel="Motor average temperature (°C)",
           title="Comparison of operating strategies")
    ax.grid(alpha=.2)
    ax.legend(frameon=False, fontsize=9)
    return fig
