# Our car, 27 December, race 1

The car drove by itself at `--race --speed 40` on our white board. **5 full laps in the first minute, 9 laps in
a row**, and then it left the lane.

| Lap | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seconds | 10.8 | 10.0 | 11.7 | 10.1 | 12.7 | 10.5 | 10.2 | 12.7 | 11.7 |

**How it was timed.** With the clock in `commands.csv`, each time the camera sees the same view on the long
straight, 2 seconds after the start. The fifth lap ended 57.4 s after G.

**Lane.** No exit found in these 9 laps. The closest was in lap 7, 72 s after G: the right wheels were on the line. In the other laps they stayed
inside it, once by only 0.1 cm (lap 9). [How it was measured](../../testing.md#races-on-the-real-car).

**Stops.** It stopped alone 5 times during the 9 laps and went on alone, twice after backing up a little. In the
first minute: 3 stops, 1 of them with backing up. Twice more it stopped for a single picture. No person pressed a key: the line at
the top of the picture shows that the program was driving all the time.

**The end.** About 113 s after G, at the end of the last bend, it kept turning right for too long and crossed the
right border. It then saw the road next to it, followed that one, and in the end stopped.

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture, for the whole drive (2,657).
- `telemetry.csv`: what the driver saw and decided.
- `overlay-floor-only.mp4`: the first 108 s, in real time, with the number of the lap. The upper part is cut out, because people
  are visible in it.

The full original and overlay videos are not on GitHub, for the same reason. They are saved for 25 pictures a second, so
they play 1.4 times too fast. For times, use the CSV.
