# Simulator race: our car

`white_1`, 40% speed, with everything that we measured on our real car: how sharply it turns, how late the wheels
answer, and pictures that come late. **5.16 laps in 60 seconds, no lane exit.** Our real car drove 5 laps in its first minute on
the same board: [race 1](../real-car-1).

```bash
python -m tools.sim_race --our-car --track white_1 --speed 40 --late 1
```

This makes the same race again.

**Files**
- `raw.mp4`, `overlay.mp4`: the original video and the one with the yellow line and the numbers. Made smaller for GitHub.
- `commands.csv`: time, frame, wheel, speed. One row for each picture.
- `telemetry.csv`: what the driver saw and decided.
