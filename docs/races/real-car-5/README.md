# Our car, 27 December, race 5

White board, `--race --speed 40`, in class in the afternoon. **6 laps in a row that nobody helped with. The last 4 took 54 seconds.**
This race also has the original video.

| Lap | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | --- | --- | --- | --- | --- | --- |
| Seconds | 28.6 | 17.6 | 12.4 | 12.5 | 13.5 | 15.7 |

**How it was timed.** With the clock in `commands.csv`, each time the camera sees the same view again. The laps begin at rows 69, 526, 782,
986, 1200 and 1401, and the last one ends at row 1629. Another view gives up to 0.7 s more or less for one lap, and 53 to 55 s for the
last four. G was pressed at 2.2 s, so 2 laps were full in the first minute, and the third one 0.6 s after it.

**Lane.** In laps 1 and 2 the car left the lane several times. It backed up 3 times and always found the way back alone. In laps 3 to 6 we found
no clear exit: a wheel was on the line in lap 3, and in lap 5 a left wheel was 1.3 cm over it for 6 pictures. The measurement can be 1 cm wrong
there. [How it was measured](../../testing.md#races-on-the-real-car).

**Stops.** It stopped once more in lap 6, backed up a little and went on alone. In lap 7 it left the lane again and somebody's hand was near it,
so we stopped counting.

**The zigzag.** You can see that the car swings from side to side all the time. The wheels turn more than our settings say, so
small mistakes get too strong corrections. A version with smaller corrections waits on the [side branch](https://github.com/AvidorLiel/amazing-race-car/tree/later-changes), because it did not drive on
the real car yet.

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture (1,784). The drive went on after that, but the file was copied while the
  program was still running, so it ends there.
- `telemetry.csv`: what the driver saw and decided.
- `raw-floor-only.mp4`: the original video of these laps, in real time. The upper part is cut out, because people are visible in it.
- `overlay-floor-only.mp4`: the same with the yellow line, the numbers and the lap.
