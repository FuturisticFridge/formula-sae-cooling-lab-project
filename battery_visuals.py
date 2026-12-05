"""Plots for accumulator thermal networks, independent of Streamlit."""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

def battery_temperature_plot(result, p, b, comparison=None):
    fig, ax = plt.subplots(figsize=(10, 4.8), layout="constrained")
    d = result["data"]
    ax.axhspan(b.minimum_c, b.maximum_c, color="#d4ead9", alpha=.4,
               label=f"Supplied battery band: {b.minimum_c:g}–{b.maximum_c:g} °C")
    ax.plot(d.time_s/60, d.battery_c, color="#c94d3f", lw=2.5, label="Battery lumped temperature")
    ax.plot(d.time_s/60, d.housing_c, color="#dd9b2f", label="Aluminum housing")
    if b.plate_enabled:
        ax.plot(d.time_s/60, d.plate_c, color="#39836a", label="Cooling plate")
    ax.plot(d.time_s/60, d.coolant_c, color="#258aa7", label="Shared mixed coolant")
    if comparison is not None:
        c = comparison["data"]
        ax.plot(c.time_s/60, c.battery_c, "--", color="#5b6070", lw=2,
                label="Battery with plate " + ("off" if b.plate_enabled else "on"))
    ax.axhline(b.minimum_c, ls=":", color="#477b56")
    ax.axhline(b.maximum_c, ls=":", color="#477b56")
    ax.set(xlabel="Time (min)", ylabel="Temperature (°C)", title="Accumulator response in the shared motor loop")
    ax.legend(fontsize=8, ncol=2); ax.grid(alpha=.18)
    return fig


def battery_network_plot(b):
    fig, ax = plt.subplots(figsize=(10.5, 4.8), layout="constrained")
    ax.set(xlim=(0, 10.5), ylim=(0, 5)); ax.axis("off")
    def box(x, y, w, h, text, color):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.08",facecolor="#f1f6f8",edgecolor=color,lw=1.5))
        ax.text(x+w/2,y+h/2,text,ha="center",va="center",fontsize=11,color=color)
    def arrow(start, end, label, xy):
        ax.add_patch(FancyArrowPatch(start,end,arrowstyle="<->",mutation_scale=13,color="#526975",lw=1.4))
        ax.text(*xy,label,ha="center",va="center",fontsize=9,color="#526975")
    box(.2,3.1,2.2,1.,"Battery modules\nLumped temperature", "#c94d3f")
    box(4.15,3.1,2.2,1.,"Aluminum housing\nLumped temperature", "#dd9b2f")
    arrow((2.5,3.6),(4.05,3.6),"Effective internal R\nPlastic / Ultem / gaps",(3.25,4.2))
    box(4.15,.65,2.2,.85,"Ambient air\nNatural exchange", "#526975")
    arrow((5.25,3.),(5.25,1.6),"Housing heat loss",(3.6,2.3))
    if b.plate_enabled:
        box(8.0,3.1,2.2,1.,"Proposed water plate\nLumped temperature", "#39836a")
        arrow((6.45,3.6),(7.9,3.6),"Contact + wall R",(7.2,4.2))
        box(8.0,.65,2.2,.85,"Shared motor coolant\nPump and radiator", "#258aa7")
        arrow((9.1,3.),(9.1,1.6),"Plate-to-water UA",(7.55,2.3))
        routing = ("Reservoir, pump, plate, motor, radiator, reservoir"
                   if b.plate_position == "Before motor" else
                   "Reservoir, pump, motor, plate, radiator, reservoir")
        ax.text(.15,.05,"Proposed series flow: "+routing,fontsize=10,color="#153447")
    else:
        ax.text(7.1,3.5,"Plate removed\nMotor loop stays active",fontsize=11,color="#526975",ha="center")
        ax.text(.15,.05,"Current accumulator: no dedicated cooling. Natural heat exchange remains possible.",fontsize=10,color="#153447")
    ax.text(.2,4.7,"Battery band: 24–60 °C. Thermal resistances and heat capacities require calibration.",fontsize=11,color="#153447")
    return fig
