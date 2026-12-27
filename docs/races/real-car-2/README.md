# Our car, 27 December, race 2

White board, `--race --speed 40`. **5 laps in a row**, 3 of them in the first minute.

The first try, not counted: after 20 seconds the video was lost for 5.3 s, so the program stopped the car. A person put it back on the
long straight and pressed G again, 38.9 s after the start of the recording. From there on it drove by itself.

| Lap | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| Seconds | 10.9 | 18.9 | 17.9 | 13.8 | 17.7 |
| Ended, seconds after G | 11.5 | 30.4 | 48.3 | 62.2 | 79.8 |

**How it was timed.** With the clock in `commands.csv`, each time the camera sees the same view again. The laps begin at rows 455, 640,
957, 1237 and 1457, and the last one ends at row 1751.

**Lane.** No exit found in these 5 laps. The wheels stayed at least 1.2 cm from the lines.
[How it was measured](../../testing.md#races-on-the-real-car).

**Stops.** It stopped 7 times in these laps and backed up 6 times, and always went on alone.
This was before the fixes of the morning: [why it corrected itself for no reason](../../benchmark/race.md#why-the-car-corrected-itself-for-no-reason).

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture, for the whole drive (1,786).
- `telemetry.csv`: what the driver saw and decided.
- `overlay-floor-only.mp4`: from just before the second G to the end, in real time, with the number of the lap. The upper part is cut
  out, because people are visible in it. The full videos are on the computer that drove the car.
