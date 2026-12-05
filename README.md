# Formula SAE Thermal Management Lab

The Streamlit lab models transient motor and coolant temperatures in a Formula SAE electric car. Accumulator mode also models the optional cooling plate on the battery housing.

## Run locally

Extract the project and open a terminal in the folder containing `app.py`. The app was tested with Python 3.9 and 3.12.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Laboratory opens first. In the sidebar, drag **Coolant pump RPM** or **Radiator fan RPM** to change the equipment and flow motion immediately. The model recalculates automatically when you release a slider. Use **Apply and run** for the remaining operating parameters. Press **Play** to see the rolling tire treads, pump impeller, fan, and moving air and coolant pulses. Use **Pause**, the time slider, or the temperature plot to inspect a point in the run. The readouts and chart share a simulation time. Wheel motion is illustrative, and the equipment and flow animations use relative speeds.

Use **Heat transfer** above the car to show the modeled heat rates and directions. In **Accumulator**, the cooling plate arrow reverses when the sign changes, and its width scales with the heat rate up to 5 kW. Click a component or choose it under **Inspect** to highlight its connections and open an animated schematic close-up. The close-up and its readings follow playback, including live pump and fan speed changes. Choose **Loop overview** to return to the full-loop readings.

Append `?preview=1` to the app URL to start playback automatically and repeat the run for a demonstration. **Pause** holds the preview on the current frame. If your browser prefers reduced motion, both links start paused. Press **Play** to enable motion in the current view.

## Suggested demonstration

1. In **Laboratory**, seek to 20:00 in the baseline run. The motor reaches about 78.0 °C at 25 W of pump and fan power.
2. In **Missions**, run **Hot day** with baseline controls. The peak motor temperature is about 103.6 °C, above the 90 °C mission limit.
3. Set the pump to 4,750 RPM and the fan to 3,000 RPM, then rerun the mission. Peak motor temperature falls to about 89.4 °C and auxiliary energy reaches 25.08 Wh against a 35 Wh budget.
4. In **Accumulator**, open **Accumulator controls** to move the proposed plate before or after the motor, or remove it. The diagram follows the chosen route. The plate arrow indicates the modeled direction of heat transfer.

## Verification

```powershell
python -m unittest discover -s tests
```

The baseline source was recovered from the line-numbered PDF listings. All 15 original files matched the published SHA-256 checksums. The new view reads the original solvers' sampled histories. `car_view.py` and `car_view/` contain the view and its bundled assets. The test suite includes checks for the data sent to the view.

The reported 6 L/min applies to the original motor loop. Hardware curves, the motor temperature limit and the added plate's flow are study assumptions. See **Model and sources** for details.
