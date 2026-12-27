# Testing strategy

Each level catches what the one before it cannot. A change goes on the car only after the first three.

| Level | Question | How |
| --- | --- | --- |
| 1. Unit | Does each part do its job? | `python -m pytest`: geometry, road finder, speed plan, packets, page |
| 2. Real pictures | Does it see the real track? | `test_golden_frames`: 8 real pictures with the dashes marked by hand |
| 3. Simulator | Does the car stay in the lane? | `test_five_laps`, `test_race_driver`: whole laps, both directions, other sheets, bad dashes, late commands |
| 4. Simulated car | Does the whole program work live? | `python -m tools.car drive --race --speed 80 --fake` |
| 5. Wheels in the air | Are steering, motor and stops right? | `python -m tools.car check` |
| 6. Track | Does it drive a lap? | slow first, then faster, the table below |

When something fails on the car, we take the picture from the recording, make it a test, and then fix it.

**Safety is tested too:** lost video, a program that hangs, a closed page and a locked phone must all stop
the car. When the Wi-Fi itself drops, only the car can stop. The last step of `check` tests that.

On GitHub the tests run after each push (`.github/workflows/tests.yml`). On a laptop they take a few minutes.

## Races in the simulator

One recorded race is in [races/simulation](races/simulation): `raw.mp4`, `overlay.mp4`, `commands.csv`
(1,500 rows, one for each picture) and `telemetry.csv`. The videos were made smaller for GitHub. 60 s at 80%,
6.13 laps, no lane exits. All the results: [benchmark/race.md](benchmark/race.md).

## Races on the real car

Every `drive` is saved in `runs/<time>/` with the same four files. Fill in one row for each race, also
the bad ones.

| Date and time | Car | Track | Speed limit | Laps in 60 s | Best lap | Lane exits | Backed up | Video link |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 27 Dec, night | not noted | white board | 40% | 5 | 10.0 s | none seen in 9 laps, then left the lane | 1 in the first minute | [race 1](races/real-car-1) |
| | | | | | | | | |
| | | | | | | | | |

How to count: start a timer at G. A lap is full when the car passes the place where it started. A lane exit
is any wheel over a black border. Upload the folder of the race to a shared drive, and put the link here.

Before the table was started, on 26 December: the car drove by camera at 55% with the first driver,
well for a while, and then left the road. That was not timed.

## Measurements of the car

| What | Car 1 | Car 2 | Written in |
| --- | --- | --- | --- |
| Turning circle, left, with byte 64 | 31 cm | | not used any more: full lock is now 32 |
| Turning circle, right, with byte 192 | 44.5 cm | | not used any more: full lock is now 224 |
| Turning circle at full lock, left / right | | | `car` in `configs/real.yaml` |
| Delay, from two recorded drives of 27 Dec (car not noted) | 0.23 s | | `car` in `configs/real.yaml` |
| Speed at 35% and at 80% | | | `configs/race.yaml` |
| Stops alone when Wi-Fi drops | | | |
