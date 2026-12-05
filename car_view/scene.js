"use strict";

const get = (id) => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
const run = JSON.parse(get("run-data").textContent);
const data = run.samples;
const times = data.time_s;
const scene = get("station");
const gauge = get("seek");
const chart = get("history");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const motionEnabled = () => !reducedMotion.matches || scene.dataset.motionOptIn === "true";
const flowTracks = [];
let shownEquipment = run;
const hasPlate = run.plate !== "off";
const hasBattery = run.battery_band_c !== null;
const fmt = (value, decimals = 1) => value == null ? "—" : value.toFixed(decimals);
const temp = (value) => value == null ? "—" : `${fmt(value)} °C`;
const power = (watts) => Math.abs(watts) >= 1000 ? `${fmt(watts / 1000, 2)} kW` : `${fmt(watts, 0)} W`;
const rpm = (value) => `${value.toLocaleString("en-US", {maximumFractionDigits: 1})} RPM`;
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const thermalScale = [
  [0, [94, 140, 255]], [30, [88, 212, 235]], [55, [129, 226, 173]],
  [80, [255, 206, 120]], [115, [255, 120, 104]],
];

function text(id, value) {
  const element = get(id);
  if (element.textContent !== value) element.textContent = value;
}

function svgElement(name, attributes) {
  const element = document.createElementNS(svgNS, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  return element;
}

function addFlowTrack(path, group, kind, spacing, phase = 0) {
  const length = path.getTotalLength();
  if (length < 20) return;

  // Sample each route once, then interpolate position and direction during playback.
  const steps = Math.ceil(length / 4);
  const points = Array.from({ length: steps + 1 }, (_, index) =>
    path.getPointAtLength(index * length / steps));
  const angles = points.slice(1).map((end, index) => {
    const start = points[index];
    return Math.atan2(end.y - start.y, end.x - start.x) * 180 / Math.PI;
  });

  const packets = svgElement("g", { class: "flow-packets", "aria-hidden": "true" });
  group.append(packets);
  const count = Math.max(1, Math.round(length / spacing));
  const shape = kind === "air" ? "M-12 0H5m-4-3 4 3-4 3" : "M-4.5 0H4.5";
  const particles = Array.from({ length: count }, () => {
    const packet = svgElement("path", { d: shape, class: `flow-packet ${kind}-packet` });
    packets.append(packet);
    return packet;
  });
  flowTracks.push({ length, points, angles, particles, kind, speed: 0, distance: phase, gap: length / count });
}

function renderFlow(elapsed) {
  if (!motionEnabled()) return;
  for (const track of flowTracks) {
    const {length, points, angles, particles, speed, gap} = track;
    if (speed === 0) continue;
    track.distance = (track.distance + elapsed * speed) % length;
    particles.forEach((packet, index) => {
      const distance = (track.distance + index * gap) % length;
      const sampled = distance / length * angles.length;
      const segment = Math.min(angles.length - 1, Math.floor(sampled));
      const start = points[segment];
      const end = points[segment + 1];
      const weight = sampled - segment;
      const x = start.x + (end.x - start.x) * weight;
      const y = start.y + (end.y - start.y) * weight;
      packet.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${angles[segment].toFixed(1)})`);
      packet.setAttribute("opacity", Math.min(.97, distance / 10, (length - distance) / 10));
    });
  }
}

function temperatureColor(value) {
  if (value == null) return "#415662";
  const temperature = clamp(value, 0, 115);
  const index = thermalScale.findIndex(([point]) => point >= temperature && point > 0);
  const [lower, cool] = thermalScale[index - 1];
  const [upper, warm] = thermalScale[index];
  const fraction = (temperature - lower) / (upper - lower);
  return `rgb(${cool.map((channel, i) => Math.round(channel + fraction * (warm[i] - channel))).join(",")})`;
}

const coolantSegments = {
  return: ["M457 176V184Q457 194 444 194H350Q331 194 331 213V225", "radiator_out_c", "radiator_out_c", "radiator reservoir"],
  reservoir: ["M369 241H378", "coolant_c", "coolant_c", "reservoir pump"],
  supply: ["M412 241H425Q437 241 437 254V266Q437 277 451 277H594Q610 277 610 262V224", "pump_out_c", "pump_out_c", "pump motor"],
  motorRadiator: ["M628 164V119Q628 106 614 106H470Q457 106 457 116", "motor_out_c", "radiator_in_c", "motor radiator"],
  pumpPlate: ["M412 241H445Q454 241 454 254H477", "pump_out_c", "plate_in_c", "pump plate"],
  plateMotor: ["M550 254H597Q610 254 610 238V224", "plate_out_c", "plate_out_c", "plate motor"],
  motorPlate: ["M628 164V151Q628 139 642 139H650Q664 139 664 154V238Q664 254 647 254H550", "motor_out_c", "plate_in_c", "motor plate"],
  plateRadiator: ["M477 254H472Q464 254 464 241V211Q464 200 477 200H553Q568 200 568 185V119Q568 106 554 106H470Q457 106 457 116", "plate_out_c", "radiator_in_c", "plate radiator"],
};

const routing = {
  off: {
    title: "Motor loop · plate off", devices: ["Motor jacket"],
    segments: ["supply", "motorRadiator"],
  },
  before: {
    title: "Plate before motor", devices: ["Accumulator plate", "Motor jacket"],
    segments: ["pumpPlate", "plateMotor", "motorRadiator"],
  },
  after: {
    title: "Plate after motor", devices: ["Motor jacket", "Accumulator plate"],
    segments: ["supply", "motorPlate", "plateRadiator"],
  },
}[run.plate];

function coolantPipe(name) {
  const [path, startField, endField, ports] = coolantSegments[name];
  const group = svgElement("g", {"data-segment": name, "data-ports": ports});
  const tube = svgElement("path", {d: path, class: "pipe-tube"});
  group.append(svgElement("path", {d: path, class: "pipe-highlight"}), svgElement("path", {d: path, class: "pipe-bed"}), tube);
  get("pipes").append(group);

  const length = tube.getTotalLength();
  group.append(svgElement("path", {d: path, class: "pipe-pulse"}));
  addFlowTrack(tube, group, "coolant", 42, 12);
  if (length > 30) {
    const distance = length * .58;
    const tip = tube.getPointAtLength(distance);
    const base = tube.getPointAtLength(distance - 2);
    const angle = Math.atan2(tip.y - base.y, tip.x - base.x) * 180 / Math.PI;
    group.append(svgElement("path", {
      d: "M-5 -3L0 0l-5 3", class: "pipe-direction",
      transform: `translate(${tip.x} ${tip.y}) rotate(${angle})`,
    }));
  }

  if (startField === endField) {
    return (row) => tube.setAttribute("stroke", temperatureColor(row[startField]));
  }
  const start = tube.getPointAtLength(0);
  const end = tube.getPointAtLength(length);
  const gradient = svgElement("linearGradient", {
    id: `temperature-${name}`, gradientUnits: "userSpaceOnUse",
    x1: start.x, y1: start.y, x2: end.x, y2: end.y,
  });
  const low = svgElement("stop", {offset: "0%"});
  const high = svgElement("stop", {offset: "100%"});
  gradient.append(low, high);
  group.prepend(gradient);
  tube.setAttribute("stroke", `url(#temperature-${name})`);
  return (row) => {
    low.setAttribute("stop-color", temperatureColor(row[startField]));
    high.setAttribute("stop-color", temperatureColor(row[endField]));
  };
}

const updatePipes = ["return", "reservoir", ...routing.segments].map(coolantPipe);
text("route", ["Reservoir", "Pump", ...routing.devices, "Radiator", "Reservoir"].join(" → "));
text("configuration", routing.title);
get("battery-reading").hidden = !hasBattery;
get("plate-parts").classList.toggle("svg-hidden", !hasPlate);
if (hasBattery && !hasPlate) text("plate", "Plate off");
for (const id of ["air-in", "air-exit"]) {
  const bank = get(id);
  bank.querySelectorAll(":scope > path:not(.signal)").forEach((lane, index) =>
    addFlowTrack(lane, bank, "air", 37, 9 + index * 15));
}
const wheelPeriod = clamp(.5 / (1 + run.ram_air_m_s / 12), .14, .5);
scene.style.setProperty("--wheel-period", `${wheelPeriod}s`);
scene.style.setProperty("--track-period", `${3.6 * wheelPeriod}s`);

function setEquipmentMotion(equipment) {
  shownEquipment = equipment;
  const {pump_rpm, fan_rpm, flow_l_min, air_m3_s, fan_speed_ratio} = equipment;
  const pending = pump_rpm !== run.pump_rpm || fan_rpm !== run.fan_rpm;
  scene.dataset.thermalPending = String(pending);
  text("diagram-note", pending ? "Heat rates and temperatures show the last solved run."
    : "Wheel motion is illustrative. Flow speeds are relative.");
  scene.dataset.coolantActive = String(flow_l_min > 0);
  scene.dataset.airActive = String(air_m3_s > 0);
  scene.dataset.fanActive = String(fan_rpm > 0);
  get("pump-shell").style.opacity = flow_l_min > 0 ? 1 : .45;
  get("pump-rotor").dataset.active = String(flow_l_min > 0);
  get("fan-rotor").dataset.active = String(fan_rpm > 0);
  for (const id of ["air-in", "air-exit"]) get(id).dataset.active = String(air_m3_s > 0);

  const coolantSpeed = flow_l_min > 0 ? Math.min(200, 34 + 31 * Math.sqrt(flow_l_min)) : 0;
  const airSpeed = air_m3_s > 0 ? Math.min(185, 42 + 104 * Math.sqrt(air_m3_s)) : 0;
  for (const track of flowTracks) track.speed = track.kind === "air" ? airSpeed : coolantSpeed;

  scene.style.setProperty("--water-period", `${clamp(2.6 / (flow_l_min / 6 + .4), .32, 5)}s`);
  scene.style.setProperty("--pump-period", `${clamp(2460 / Math.max(pump_rpm, 100), .3, 4)}s`);
  scene.style.setProperty("--fan-period", `${clamp(.52 / Math.max(fan_speed_ratio, .05), .28, 5)}s`);
  scene.style.setProperty("--air-period", `${clamp(1.9 / (.43 + air_m3_s / .15), .24, 4)}s`);
  scene.style.setProperty("--air-width", clamp(1.5 + Math.sqrt(air_m3_s) * 2.8, 1.5, 4.8));

  text("circulation", `${fmt(flow_l_min, 2)} L/min · ${rpm(pump_rpm)}`);
  text("airflow", `${fmt(air_m3_s, 3)} m³/s · ${rpm(fan_rpm)}`);
  const fanAir = Math.max(0, air_m3_s - run.ram_air_m3_s);
  text("air-split", air_m3_s > 0
    ? `Fan ${fmt(fanAir, 3)} · ram ${fmt(run.ram_air_m3_s, 3)} m³/s`
    : "Forced air off · natural convection modeled");
}

setEquipmentMotion(run);
text("aux-power", `${fmt(run.auxiliary_w, 2)} W`);
for (const detail of [
  run.profile === "Load step" ? "Stepped load" : `${run.profile} load`, `Ambient ${temp(run.ambient_c)}`,
  `Finned area ${fmt(run.radiator_area_m2, 2)} m²`,
  `Air capture ${fmt(run.airflow_factor, 2)}×`, `External heat pickup ${power(run.external_heat_w)}`,
]) {
  const label = document.createElement("span");
  label.textContent = detail;
  get("settings").append(label);
}

// Temperature and heat-transfer states interpolate between solver samples.
// At a duplicated boundary the rightmost row supplies the new load.
function sampleAt(time) {
  let low = 0;
  let high = times.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (times[middle] <= time) low = middle + 1;
    else high = middle;
  }
  const index = Math.max(0, low - 1);
  const next = Math.min(index + 1, times.length - 1);
  const fraction = next === index ? 0 : (time - times[index]) / (times[next] - times[index]);
  const row = {};
  for (const [field, values] of Object.entries(data)) {
    const start = values[index];
    const end = values[next];
    row[field] = field === "motor_heat_w" || start == null || end == null
      ? start : start + (end - start) * fraction;
  }
  return row;
}

const heatTransfers = {
  jacket: {
    field: "jacket_w",
    forward: "to coolant",
    reverse: "to motor",
  },
  radiator: {
    field: "radiator_w",
    forward: "to air",
    reverse: "from air",
  },
  plate: {
    field: "plate_to_coolant_w",
    forward: "to coolant",
    reverse: "from coolant",
  },
};
const enabledTransfers = Object.entries(heatTransfers).filter(([name]) => name !== "plate" || hasPlate);
const heatToggle = get("toggle-heat");
let heatOverlay = true;
get("plate-heat-reading").hidden = !hasPlate;
get("plate-heat-scale").hidden = !hasPlate;

function heatRate(watts, transfer) {
  if (Math.abs(watts) < .5) return "0 W";
  const direction = watts >= 0 ? transfer.forward : transfer.reverse;
  return `${power(Math.abs(watts))} · ${direction}`;
}

function updateHeatOverlay(row) {
  for (const [name, transfer] of enabledTransfers) {
    text(`${name}-heat-rate`, heatRate(row[transfer.field], transfer));
  }
  if (!hasPlate) return;

  const arrow = get("plate-heat-arrow");
  const watts = row.plate_to_coolant_w;
  const visible = Math.abs(watts) >= .5;
  const [path, direction] = watts >= 0 ? ["M567 229V254", "to-coolant"] : ["M567 254V229", "to-plate"];
  arrow.classList.toggle("svg-hidden", !visible);
  arrow.dataset.direction = visible ? direction : "none";
  if (visible) {
    if (arrow.getAttribute("d") !== path) arrow.setAttribute("d", path);
    arrow.setAttribute("stroke-width", (1.6 + .0015 * Math.min(Math.abs(watts), 5000)).toFixed(2));
  }
}

function setHeatOverlay(enabled) {
  heatOverlay = enabled;
  heatToggle.setAttribute("aria-pressed", String(enabled));
  get("heat-arrows").classList.toggle("svg-hidden", !enabled);
  get("heat-summary").hidden = !enabled;
  if (enabled) updateHeatOverlay(sampleAt(cursor));
}

const components = {
  radiator: {title: "Radiator", readings: [
    ["Coolant inlet", (row) => temp(row.radiator_in_c)],
    ["Coolant outlet", (row) => temp(row.radiator_out_c)],
    ["Heat transfer", (row) => heatRate(row.radiator_w, heatTransfers.radiator)],
  ]},
  fan: {title: "Radiator fan", readings: [
    ["Speed", () => rpm(shownEquipment.fan_rpm)],
    ["Fan airflow", () => `${fmt(Math.max(0, shownEquipment.air_m3_s - run.ram_air_m3_s), 3)} m³/s`],
    ["Ram airflow", () => `${fmt(run.ram_air_m3_s, 3)} m³/s`],
    ["Electrical power", () => `${fmt(shownEquipment.fan_w, 2)} W`],
  ]},
  reservoir: {title: "Reservoir", readings: [
    ["Mixed coolant", (row) => temp(row.coolant_c)],
    ["Return coolant", (row) => temp(row.radiator_out_c)],
    ["Coolant flow", () => `${fmt(shownEquipment.flow_l_min, 2)} L/min`],
  ]},
  pump: {title: "Coolant pump", readings: [
    ["Speed", () => rpm(shownEquipment.pump_rpm)],
    ["Coolant flow", () => `${fmt(shownEquipment.flow_l_min, 2)} L/min`],
    ["Electrical power", () => `${fmt(shownEquipment.pump_w, 2)} W`],
    ["Coolant outlet", (row) => temp(row.pump_out_c)],
  ]},
  motor: {title: "Motor jacket", readings: [
    ["Motor average", (row) => temp(row.motor_c)],
    ["Coolant inlet", (row) => temp(run.plate === "before" ? row.plate_out_c : row.pump_out_c)],
    ["Coolant outlet", (row) => temp(row.motor_out_c)],
    ["Heat transfer", (row) => heatRate(row.jacket_w, heatTransfers.jacket)],
  ]},
  battery: {title: "Accumulator", readings: [
    ["Bulk battery", (row) => temp(row.battery_c)],
    ["Housing", (row) => temp(row.housing_c)],
    ["Cooling plate", (row) => hasPlate ? temp(row.plate_c) : "Off"],
  ]},
  plate: {title: "Cooling plate", readings: [
    ["Plate temperature", (row) => temp(row.plate_c)],
    ["Coolant inlet", (row) => temp(row.plate_in_c)],
    ["Coolant outlet", (row) => temp(row.plate_out_c)],
    ["Heat transfer", (row) => heatRate(row.plate_to_coolant_w, heatTransfers.plate)],
  ]},
};
if (!hasBattery) delete components.battery;
if (!hasPlate) delete components.plate;

const hotspots = [...document.querySelectorAll(".component-hotspot")];
const pipeGroups = [...get("pipes").querySelectorAll("[data-ports]")];
const componentPicker = get("inspect-component");
const componentViews = new Map([...get("component-closeup").querySelectorAll("[data-closeup]")].map((view) => [
  view.dataset.closeup, {
    view,
    surfaces: [...view.querySelectorAll("[data-temperature]")],
    heatPaths: [...view.querySelectorAll("[data-closeup-heat]")],
  },
]));
let selectedComponent = "";
let inspectorReadings = [];
let activeView;

function updateInspector(row) {
  for (const {read, output} of inspectorReadings) {
    const value = read(row);
    if (output.textContent !== value) output.textContent = value;
  }
  if (!activeView) return;
  for (const surface of activeView.surfaces) {
    const tint = temperatureColor(row[surface.dataset.temperature]);
    if (surface.style.getPropertyValue("--detail-tint") !== tint) surface.style.setProperty("--detail-tint", tint);
  }
  for (const path of activeView.heatPaths) {
    const watts = row[path.dataset.closeupHeat];
    const magnitude = Math.abs(watts);
    const direction = magnitude >= .5 ? (watts > 0 ? "forward" : "reverse") : "none";
    path.dataset.direction = direction;
    path.style.setProperty("--detail-heat-period", `${(.35 + 1.15 / (1 + magnitude / 650)).toFixed(2)}s`);
  }
}

function inspectComponent(key) {
  const component = components[key];
  selectedComponent = component ? key : "";
  scene.dataset.componentView = selectedComponent;
  componentPicker.value = selectedComponent;
  get("loop-overview").hidden = Boolean(component);
  get("component-detail").hidden = !component;

  const route = selectedComponent === "battery" ? (hasPlate ? "plate" : "") : selectedComponent;
  scene.dataset.inspected = route;
  for (const group of pipeGroups) group.classList.toggle("pipe-selected", group.dataset.ports.split(" ").includes(route));
  for (const hotspot of hotspots) hotspot.setAttribute("aria-pressed", String(hotspot.dataset.component === selectedComponent));

  const list = get("component-readings");
  list.replaceChildren();
  inspectorReadings = [];
  activeView?.view.classList.add("svg-hidden");
  activeView = componentViews.get(selectedComponent);
  if (!component) return;
  text("component-title", component.title);
  if (activeView) {
    text("closeup-title", `${component.title} schematic close-up`);
    text("closeup-description", activeView.view.dataset.description);
    activeView.view.classList.remove("svg-hidden");
  }
  for (const [label, read] of component.readings) {
    const item = document.createElement("div");
    const term = document.createElement("dt");
    const output = document.createElement("dd");
    term.textContent = label;
    item.append(term, output);
    list.append(item);
    inspectorReadings.push({read, output});
  }
  updateInspector(sampleAt(cursor));
}

for (const hotspot of hotspots) {
  const key = hotspot.dataset.component;
  hotspot.hidden = !components[key];
  if (!components[key]) continue;
  componentPicker.add(new Option(components[key].title, key));
  hotspot.addEventListener("click", () => inspectComponent(selectedComponent === key ? "" : key));
}
componentPicker.addEventListener("change", () => inspectComponent(componentPicker.value));
heatToggle.addEventListener("click", () => setHeatOverlay(!heatOverlay));

function updateCar(row) {
  for (const update of updatePipes) update(row);
  get("motor-temp").style.fill = temperatureColor(row.motor_c);
  get("reservoir-temp").style.fill = temperatureColor(row.coolant_c);
  get("motor-glow").style.opacity = clamp(row.motor_heat_w / 14500, 0, .53);
  get("air-exit").style.color = row.radiator_w > 5 ? "#ffd097" : "#9edfd9";
  get("air-exit").style.opacity = clamp(.55 + Math.abs(row.radiator_w) / 5200, .55, .96);

  const warnings = [];
  const motorOver = row.motor_c > run.motor_limit_c;
  if (motorOver) warnings.push("Motor over limit");
  const liquid = [row.coolant_c, row.pump_out_c, row.motor_out_c,
    row.radiator_in_c, row.radiator_out_c, row.plate_in_c, row.plate_out_c];
  if (liquid.some((value) => value != null && (value <= 0 || value > run.coolant_limit_c))) {
    warnings.push("Coolant outside model range");
  }
  if (hasBattery) {
    const [minimum, maximum] = run.battery_band_c;
    if (row.battery_c < minimum) warnings.push("Battery below band");
    if (row.battery_c > maximum) warnings.push("Battery above band");
    get("battery-temp").style.fill = temperatureColor(row.battery_c);
    get("housing-temp").style.fill = temperatureColor(row.housing_c);
    text("battery", `${fmt(row.battery_c)} / ${temp(row.housing_c)}`);
  }
  if (hasPlate) {
    get("plate-temp").style.fill = temperatureColor(row.plate_c);
    text("plate", `Plate ${temp(row.plate_c)} · ${heatRate(row.plate_to_coolant_w, heatTransfers.plate)}`);
  }
  get("warning").hidden = warnings.length === 0;
  text("warning", warnings.join(" · "));
  text("motor", temp(row.motor_c));
  get("motor").classList.toggle("over", motorOver);
  const jacketDirection = row.jacket_w < -.5 ? "from coolant" : "to coolant";
  text("motor-heat", `${power(row.motor_heat_w)} generated · ${power(Math.abs(row.jacket_w))} ${jacketDirection}`);
  text("coolant", `Reservoir ${temp(row.coolant_c)}${shownEquipment.flow_l_min === 0 ? " · Pump stopped" : ""}`);
  const rejection = row.radiator_w;
  const airDirection = rejection < -.5 ? " from air" : rejection > .5 ? " to air" : "";
  text("radiator", `${power(Math.abs(rejection))}${airDirection}`);
  text("radiator-ports", shownEquipment.flow_l_min === 0 || row.radiator_in_c == null ? "No circulating inlet / outlet"
    : `Coolant ${fmt(row.radiator_in_c)} → ${temp(row.radiator_out_c)}`);
  text("aux-detail", `Pump ${fmt(run.pump_w, 2)} + fan ${fmt(run.fan_w, 2)} W · ${fmt(row.auxiliary_j / 3600, 2)} Wh used`);
  if (heatOverlay) updateHeatOverlay(row);
  updateInspector(row);
}

const series = [
  {field: "motor_c", label: "Motor", color: "#ffab7e"},
  {field: "coolant_c", label: "Mixed coolant", color: "#75d8ef"},
];
if (hasBattery) {
  series.push({field: "battery_c", label: "Battery", color: "#d5b6f7"});
  series.push({field: "housing_c", label: "Housing", color: "#e5d483"});
}
if (hasPlate) series.push({field: "plate_c", label: "Plate", color: "#8de1ad"});
if (data.paired_battery_c) series.push({
  field: "paired_battery_c", label: hasPlate ? "Battery with plate off" : "Battery with plate on",
  color: "#a8b4c6", dash: "5 4",
});

for (const trace of [
  ...series, {label: `Motor limit ${temp(run.motor_limit_c)}`, color: "#e28c89", dash: "4 4"},
  ...(hasBattery ? [{label: `Battery band ${run.battery_band_c.join("–")} °C`, color: "#80b8a0", band: true}] : []),
]) {
  const label = document.createElement("li");
  label.className = trace.band ? "band" : trace.dash ? "reference" : "";
  label.style.setProperty("--series", trace.color);
  label.textContent = trace.label;
  get("legend").append(label);
}

const bounds = [run.motor_limit_c, ...(run.battery_band_c || [])];
for (const {field} of series) bounds.push(Math.min(...data[field]), Math.max(...data[field]));
const minimum = Math.min(...bounds);
const maximum = Math.max(...bounds);
const requiredStep = Math.max(10, maximum - minimum) / 4;
const order = 10 ** Math.floor(Math.log10(requiredStep));
const step = [1, 2, 5, 10].map((number) => number * order).find((number) => number >= requiredStep);
const lower = Math.floor((minimum - .01) / step) * step;
const upper = Math.ceil((maximum + .01) / step) * step;

let width = 0;
let plot;
let cursor = 0;
let playing = false;
let lastTick = null;
let frameId;

function drawHistory() {
  const graphWidth = Math.round(chart.clientWidth);
  if (graphWidth < 120 || width === graphWidth) return;
  width = graphWidth;
  const height = chart.clientHeight;
  const left = 52;
  const right = width - 15;
  const top = 13;
  const bottom = height - 26;
  const x = (time) => left + time / run.duration_s * (right - left);
  const y = (temperature) => bottom - (temperature - lower) / (upper - lower) * (bottom - top);
  const tickCount = width < 500 ? 4 : 6;

  const grid = [];
  for (let tick = lower; tick <= upper + step / 10; tick += step) {
    const altitude = y(tick);
    grid.push(`<path d="M${left} ${altitude}H${right}" stroke="#30444d"/>
      <text x="${left - 7}" y="${altitude + 3.5}" text-anchor="end">${fmt(tick, step < 1 ? 1 : 0)}</text>`);
  }
  for (let tick = 0; tick <= tickCount; tick += 1) {
    const time = run.duration_s * tick / tickCount;
    const position = x(time);
    const anchor = tick === tickCount ? "end" : "middle";
    const label = fmt(time / 60, Number.isInteger(time / 60) ? 0 : 1);
    grid.push(`<path d="M${position} ${top}V${bottom}" stroke="#293b45"/>
      <text x="${position}" y="${height - 9}" text-anchor="${anchor}">${label}${tick === tickCount ? " min" : ""}</text>`);
  }
  const band = hasBattery ? `<rect x="${left}" y="${y(run.battery_band_c[1])}" width="${right - left}"
      height="${y(run.battery_band_c[0]) - y(run.battery_band_c[1])}" fill="#76bd9d" fill-opacity=".10"/>` : "";
  const traces = series.map(({field, color, dash}) => {
    const path = data[field].map((value, i) => `${i === 0 ? "M" : "L"}${x(times[i]).toFixed(2)} ${y(value).toFixed(2)}`).join("");
    return `<path d="${path}" stroke="${color}" ${dash ? `stroke-dasharray="${dash}"` : ""} stroke-width="2" fill="none"/>`;
  });
  const markers = series.map(({field, color}) => `<circle id="dot-${field}" r="3.5" fill="${color}" stroke="#132029" stroke-width="1"/>`);
  chart.setAttribute("viewBox", `0 0 ${width} ${height}`);
  chart.innerHTML = `${band}${grid.join("")}
    <path d="M${left} ${y(run.motor_limit_c)}H${right}" stroke="#e28c89" stroke-opacity=".82" stroke-dasharray="5 4"/>
    ${traces.join("")}<text x="8" y="${top + 3}">°C</text>
    <line id="plot-cursor" y1="${top}" y2="${bottom}" stroke="#ebf6f5" stroke-opacity=".74"/>
    ${markers.join("")}`;
  plot = {x, y, start: left, end: right};
  updateChart(sampleAt(cursor));
}

function updateChart(row) {
  if (!plot) return;
  const position = plot.x(cursor);
  const crosshair = get("plot-cursor");
  crosshair.setAttribute("x1", position);
  crosshair.setAttribute("x2", position);
  for (const {field} of series) {
    const dot = get(`dot-${field}`);
    dot.setAttribute("cx", position);
    dot.setAttribute("cy", plot.y(row[field]));
  }
}

function clockTime(seconds) {
  const total = Math.floor(seconds);
  const minutes = Math.floor(total / 60);
  const remainder = String(total % 60).padStart(2, "0");
  if (run.duration_s < 3600) return `${minutes}:${remainder}`;
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}:${remainder}`;
}

function renderTime(time) {
  cursor = clamp(time, 0, run.duration_s);
  gauge.value = cursor;
  const timestamp = `${clockTime(cursor)} / ${clockTime(run.duration_s)}`;
  text("clock", timestamp);
  gauge.setAttribute("aria-valuetext", `${Math.floor(cursor)} seconds of ${run.duration_s}`);
  const row = sampleAt(cursor);
  updateCar(row);
  updateChart(row);
}

function setPlaying(active) {
  const canAnimate = motionEnabled();
  playing = active && canAnimate;
  scene.dataset.playing = String(playing);
  get("motion-note").hidden = canAnimate;
  text("play-label", playing ? "Pause" : "Play");
  text("play-icon", playing ? "❚❚" : "▶");
  cancelAnimationFrame(frameId);
  lastTick = null;
  if (playing) frameId = requestAnimationFrame(tick);
}

function tick(now) {
  if (lastTick !== null) {
    const elapsed = (now - lastTick) / 1000;
    renderFlow(elapsed);
    const nextTime = cursor + elapsed * Number(get("speed").value);
    renderTime(run.loop_preview ? nextTime % run.duration_s : nextTime);
  }
  lastTick = now;
  if (cursor === run.duration_s) setPlaying(false);
  else frameId = requestAnimationFrame(tick);
}

function seek(time) {
  setPlaying(false);
  renderTime(time);
}

get("play").addEventListener("click", () => {
  if (!playing) {
    if (!motionEnabled()) scene.dataset.motionOptIn = "true";
    if (cursor === run.duration_s) renderTime(0);
  }
  setPlaying(!playing);
});
get("reset").addEventListener("click", () => seek(0));
gauge.max = run.duration_s;
gauge.addEventListener("input", () => seek(Number(gauge.value)));
gauge.addEventListener("keydown", (event) => {
  const targets = {ArrowLeft: cursor - 1, ArrowDown: cursor - 1, ArrowRight: cursor + 1,
    ArrowUp: cursor + 1, Home: 0, End: run.duration_s};
  if (Object.prototype.hasOwnProperty.call(targets, event.key)) {
    event.preventDefault();
    seek(targets[event.key]);
  }
});
chart.addEventListener("click", (event) => {
  if (plot) {
    const position = event.clientX - chart.getBoundingClientRect().left;
    seek((position - plot.start) / (plot.end - plot.start) * run.duration_s);
  }
});
document.addEventListener("visibilitychange", () => {
  lastTick = null;
  if (document.hidden && playing && !run.loop_preview) setPlaying(false);
});

const rpmControls = run.rpm_controls;
const resumeKey = rpmControls && `${rpmControls.channel}:${hasBattery ? "accumulator" : "laboratory"}`;
let resumed = null;
if (resumeKey) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(resumeKey));
    if (saved && Date.now() - saved.savedAt < 30000
        && saved.pumpRpm === run.pump_rpm && saved.fanRpm === run.fan_rpm) {
      sessionStorage.removeItem(resumeKey);
      resumed = saved;
    }
  } catch {
    // The cutaway can still run where browser storage is unavailable.
  }
}

if (rpmControls && "BroadcastChannel" in window) {
  try {
    const channel = new BroadcastChannel(rpmControls.channel);
    channel.addEventListener("message", ({data: message}) => {
      const speeds = message?.speeds;
      if (!Array.isArray(speeds) || speeds.length !== 2 || !speeds.every(Number.isFinite)) return;
      const [pump_rpm, fan_rpm] = speeds;
      const pumpRatio = pump_rpm / rpmControls.pump_ref_rpm;
      const fanRatio = fan_rpm / rpmControls.fan_ref_rpm;
      if (pumpRatio < 0 || pumpRatio > 1 || fanRatio < 0 || fanRatio > 1) return;

      setEquipmentMotion({
        pump_rpm, fan_rpm, fan_speed_ratio: fanRatio,
        flow_l_min: rpmControls.pump_ref_l_min * pumpRatio,
        air_m3_s: run.ram_air_m3_s + rpmControls.fan_ref_captured_m3_s * fanRatio,
        pump_w: rpmControls.pump_ref_power_w * pumpRatio ** 3,
        fan_w: rpmControls.fan_ref_power_w * fanRatio ** 3,
      });
      if (!playing) {
        renderFlow(0);
        updateCar(sampleAt(cursor));
      }

      // A committed slider value makes Streamlit replace the iframe with a new solution.
      if (message.commit && (pump_rpm !== run.pump_rpm || fan_rpm !== run.fan_rpm)) {
        try {
          sessionStorage.setItem(resumeKey, JSON.stringify({
            pumpRpm: pump_rpm, fanRpm: fan_rpm, time: cursor,
            rate: get("speed").value, playing, motionOptIn: scene.dataset.motionOptIn,
            component: selectedComponent, heatOverlay,
            savedAt: Date.now(),
          }));
        } catch {
          // Playback falls back to the view's normal start behavior.
        }
      }
    });
    channel.postMessage({request: "current-speeds"});
  } catch (error) {
    if (error.name !== "SecurityError") throw error;
  }
}

new ResizeObserver(drawHistory).observe(chart);
if (resumed) {
  get("speed").value = resumed.rate;
  if (resumed.motionOptIn === "true") scene.dataset.motionOptIn = "true";
  inspectComponent(resumed.component || "");
  setHeatOverlay(resumed.heatOverlay !== false);
}
renderFlow(0);
renderTime(resumed?.time ?? 0);
setPlaying(resumed?.playing ?? run.loop_preview);
