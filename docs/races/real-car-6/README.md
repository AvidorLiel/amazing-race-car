# Our car, 27 December, race 6: the best one

White board, `--race --speed 40`, in class in the evening. **Almost 5 minutes, about 24 laps, and it never backed up. 5 laps in the
first minute.** This race has the original video too.

**[See it from above](phone-from-above.mp4)**: the first 77 seconds, filmed in class with a phone.

- **First part:** 11 laps in a row, and the twelfth was almost full when a hand took the car.
- **At 139 seconds** a person picked the car up while it was driving, turned it around and put it back on the road.
- **Second part:** it went on alone in the other direction, 12 laps in a row, until the end of the recording.

| Lap, first part | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seconds | 10.0 | 10.9 | 11.0 | 11.2 | 11.2 | 11.1 | 11.5 | 11.5 | 11.4 | 11.6 | 11.5 |

In the other direction the laps took 11.1 to 11.5 s, and the last three 12.2 to 13.8 s.

**How it was timed.** With the clock in `commands.csv`. Every picture is compared with the pictures of one lap, so we know where on the
board the car is. In the first part a lap begins in the middle of the long straight, at 5.8 s. The car started at 3.7 s and was back
at its starting place for the fifth time at 58.8 s, 55 seconds later. We repeated this with three different laps to compare with, and the
laps came out the same within 0.2 s. A video that we filmed from outside with a phone gives the same first 6 laps within 0.2 s.

**Lane.** In the phone video, which shows the first 77 seconds, the car never came near a border: at most 57% of the way from the middle of
the road to a border. After that the lane was not measured.

**Stops.** None by itself. The only one is the moment when it was turned by hand.

**The version.** The settings that were saved with this race are the ones that are in the project now, and so is the driving code.

**Files**
- `commands.csv`: time, frame, wheel, speed. One row for each picture (5,159).
- `telemetry.csv`: what the driver saw and decided.
- `raw-floor-only.mp4`: the original video, in real time. The upper part is cut out, because people are visible in it.
- `overlay-floor-only.mp4`: the same with the yellow line, the numbers and the lap.
- `phone-from-above.mp4`: the same race from outside, filmed in class with a phone. The program made every picture look straight from
  above, so only the board is visible. No sound. The clock starts when the car starts.
