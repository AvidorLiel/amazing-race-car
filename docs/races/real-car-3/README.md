# Our car, 27 December, race 3

White board, `--race --speed 40`. **12 laps in a row in 3 minutes and 49 seconds.** In the recording nobody touches the car.
3 laps in the first minute.

| Lap | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seconds | 25.6 | 16.0 | 14.0 | 19.6 | 17.2 | 17.7 | 21.4 | 19.1 | 14.1 | 18.4 | 26.0 | 19.5 |

**How it was timed.** With the clock in `commands.csv`, each time the camera sees the same view again. The laps begin at rows 90, 615,
949, 1232, 1619, 1965, 2314, 2733, 3113, 3395, 3762 and 4280, and the last one ends at row 4649. The third lap ended 56.8 s after G.

**Lane.** One exit found in these 12 laps, in the first one, 3 s after G: the right wheels were up to 1.7 cm over the line. The car stopped, backed
up and went on by itself. In the other 11 laps the wheels stayed at least 0.7 cm inside the lines.
[How it was measured](../../testing.md#races-on-the-real-car).

**Stops.** It stopped 15 times, each time backed up a little, and always went on alone. It also drove more slowly than in race 1 with the
same command: about 20 cm/s and not 34, probably because of the battery. That is the main reason why the laps are slower.
This was before the fixes of the morning: [why it corrected itself for no reason](../../benchmark/race.md#why-the-car-corrected-itself-for-no-reason).

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture, for the whole drive (4,942).
- `telemetry.csv`: what the driver saw and decided.
- `overlay-floor-only.mp4`: these laps, in real time, with the number of the lap. The upper part is cut out, because people are visible
  in it. The full videos are on the computer that drove the car.
