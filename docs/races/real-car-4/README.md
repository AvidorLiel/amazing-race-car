# Our car, 27 December, race 4

Our pink board (`pink_2`), `--race --speed 40`. **8 laps in a row in 3 minutes and 18 seconds.** In the recording nobody touches the car
in these laps. 2 laps in the first minute.

| Lap | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seconds | 13.5 | 21.7 | 34.4 | 21.4 | 30.7 | 24.7 | 15.1 | 36.4 |

**How it was timed.** With the clock in `commands.csv`, each time the camera sees the same view again. The laps begin at rows 82, 358,
753, 1361, 1734, 2291, 2734 and 3004, and the last one ends at row 3670.

**Lane.** No exit found in these 8 laps, but three times a left wheel was on the line, in laps 3, 6 and 8.
[How it was measured](../../testing.md#races-on-the-real-car).

**Stops.** It stopped 25 times and backed up 24 times in these laps, and always went on alone. Later it gave
up (`lost`, at 215 s) and a person pressed G again. Then it drove two more laps of **8.3 and 9.5 s**, almost without stopping: so this is
what the car can do on this board. They are not in the clip.
This was before the fixes of the morning: [why it corrected itself for no reason](../../benchmark/race.md#why-the-car-corrected-itself-for-no-reason).

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture, for the whole drive (6,413).
- `telemetry.csv`: what the driver saw and decided.
- `overlay-floor-only.mp4`: these 8 laps, in real time, with the number of the lap. The upper part is cut out, because people are visible
  in it. The full videos are on the computer that drove the car.
