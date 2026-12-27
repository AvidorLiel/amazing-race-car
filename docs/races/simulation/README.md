# Simulator race: the ideal car

`pink_1`, 80% speed, a car that turns in a 20 cm circle. **6.17 laps in 60 seconds, no lane exit**: a first lap of 10.2 s, and then 9.7 s
each. It is better than our real car, and shows what the same program can do with a car that turns sharply.

```bash
python -m tools.sim_race
```

This makes the same race again.

**Files**
- `raw.mp4`, `overlay.mp4`: the original video and the one with the yellow line and the numbers. Made smaller for GitHub.
- `commands.csv`: time, frame, wheel, speed. One row for each picture.
- `telemetry.csv`: what the driver saw and decided.
