# Testing strategy

Each level catches what the one before it cannot. A change goes on the car only after the first three.

| Level | Question | How |
| --- | --- | --- |
| 1. Unit | Does each part do its job? | `python -m pytest`: geometry, road finder, speed plan, packets, page |
| 2. Real pictures | Does it see the real track? | `test_golden_frames`: 16 real pictures with the dashes marked by hand, 7 of them from our own drives, and one where it must not guess |
| 3. Simulator | Does the car stay in the lane? | `test_five_laps`, `test_race_driver`: whole laps, both directions, other sheets, bad dashes, late commands, and our own measured car on both of our boards. `test_late_video`: pictures that come late or broken, as in our recorded drives |
| 4. Simulated car | Does the whole program work live? | `python -m tools.car drive --race --speed 80 --fake` |
| 5. Wheels in the air | Are steering, motor and stops right? | `python -m tools.car check` |
| 6. Track | Does it drive a lap? | slow first, then faster, the table below |

When something fails on the car, we take the picture from the recording, make it a test, and then fix it.

**Looking at an old drive again.** The newest driver gets all the pictures of a recorded drive, one by one, and we note where
it would stop. This does not show where the car would go, because the pictures stay the same. But it shows at once
whether an old mistake is gone. The result is in [benchmark/race.md](benchmark/race.md#why-the-car-corrected-itself-for-no-reason).

**Safety is tested too:** lost video, a program that hangs, a closed page and a locked phone must all stop
the car. When the Wi-Fi itself drops, only the car can stop. The last step of `check` tests that.

On GitHub the tests run after each push (`.github/workflows/tests.yml`). On a laptop they take a few minutes.

## Races in the simulator

Two recorded races, 60 s each, with `raw.mp4`, `overlay.mp4`, `commands.csv` (one row for each picture) and
`telemetry.csv`. The videos were made smaller for GitHub.

| Race | Car | Track | Speed limit | Laps in 60 s | Lane exits |
| --- | --- | --- | --- | --- | --- |
| [simulation](races/simulation) | ideal, turns in 20 cm | `pink_1` | 80% | 6.17 | 0 |
| [simulation-our-car](races/simulation-our-car) | ours, as measured, with late pictures | `white_1` | 40% | 5.16 | 0 |

All the results: [benchmark/race.md](benchmark/race.md).

## Races on the real car

Every `drive` is saved in `runs/<time>/` with the same four files. Fill in one row for each race, also
the bad ones.

| Date and time | Car | Track | Speed limit | Laps in 60 s | Best lap | Lane exits | Backed up | Video link |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 27 Dec, night | not noted | white board | 40% | 5 | 10.0 s | none found in 9 laps, once a wheel on the line. Then it left the lane | 1 in the first minute | [race 1](races/real-car-1) |
| 27 Dec, night | not noted | white board | 40% | 3 | 10.9 s | none found in 5 laps | 4 in the first minute | [race 2](races/real-car-2), 5 laps in a row |
| 27 Dec, night | not noted | white board | 40% | 3 | 14.0 s | 1 in 12 laps, at the start of the first | 3 in the first minute | [race 3](races/real-car-3), 12 laps in a row, in 3:49 minutes |
| 27 Dec, night | not noted | pink board `pink_2` | 40% | 2 | 13.5 s | none found in 8 laps, 3 times a wheel on the line | 6 in the first minute | [race 4](races/real-car-4), 8 laps in a row. Later two more, of 8.3 and 9.5 s |
| 27 Dec, 17:00, in class | not noted | white board | 40% | 2, the third at 60.6 s. Later 4 laps in 54 s | 12.4 s | several in laps 1 and 2. In laps 3 to 6 once a wheel up to 1.3 cm over | 3 in the first minute | [race 5](races/real-car-5), 6 laps in a row, with the original video |
| 27 Dec, evening, in class | not noted | white board | 40% | **5** | 10.0 s | none in the first 77 s, measured in a phone video from outside. After that not measured | never | [race 6](races/real-car-6), 11 laps in a row, turned around by hand, then 12 in the other direction |
| | | | | | | | | |

The first four are from before the fixes of 27 December, in the morning. Races 5 and 6 were driven with the driving code that is in the project
now. The times come from the clock in `commands.csv`, and the minute starts at G.

How to count: start a timer at G. A lap is full when the car passes the place where it started. A lane exit
is any wheel over a black border. Upload the folder of the race to a shared drive, and put the link here.

**How the lane exits in these races were measured.** From the recordings, picture by picture. The program finds both borders,
moves them by the car's own motion, and so knows how far the outer sides of the wheels are from them. Then we looked at the pictures of
each place where it said "over". One of them was wrong: race 3, lap 6, just after backing up. The lines are 0.4 cm wide, so "on the line"
means up to 0.5 cm over the inner edge. The one real exit in races 1 to 4 was 1.7 cm.

*How far to trust it:* in 12 simulated races, where the truth is known, it found 11 of 12 exits. Near a border the distance was right
within 0.5 cm in 75% of the pictures, and within 1 cm in 91%. In races 1 to 4 it is known in 92%, 86%, 84% and 74% of the
pictures, and in each lap of race 5 in 81% to 100%. The others are mostly bends and backing up, where a border is out of view. So a short exit could still be missed.

Before the table was started, on 26 December: the car drove by camera at 55% with the first driver,
well for a while, and then left the road. That was not timed.

## Measurements of the car

| What | Car 1 | Car 2 | Written in |
| --- | --- | --- | --- |
| Turning circle, left, with byte 64 | 31 cm | | not used any more: full lock is now 32 |
| Turning circle, right, with byte 192 | 44.5 cm | | not used any more: full lock is now 224 |
| Turning circle at full lock, from four recorded drives (car not noted) | 37 to 45 cm left, 26 to 29 cm right | | `car` in `configs/real.yaml` |
| Delay, from four recorded drives of 27 Dec (car not noted) | 0.18 to 0.21 s | | `car` in `configs/real.yaml` |
| Camera (car not noted) | 3.18 cm high, looks up 3.5 degrees | | `camera` in `configs/sim.yaml` |
| Camera angle with `tools.camera_angle`, in four drives (car not noted) | 3.2, 3.4, 3.6 and 4.1 degrees up | | the same |
| Speed at 40%, in four recorded drives (car not noted) | 34, 32, 20 and 18 cm/s | | `car` in `configs/real.yaml` |
| Speed backward at 35%, 64 times in four drives (car not noted) | 4 to 16 cm/s, mostly 9 | | `backward_cm_s` in `configs/sim.yaml` |
| Speed at 35% and at 80% | | | `configs/race.yaml` |
| Stops alone when Wi-Fi drops | | | |
