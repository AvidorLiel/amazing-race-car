# Tuning and benchmark

All numbers were measured on 26 December 2026. "Simulator" means the driver saw only simulated camera
pictures. The true position was used only for counting.

## How we "train"

There is no learned model. Training means choosing the numbers in `configs/race.yaml`:

1. Change one number. Run the same laps in the simulator, both directions, and other random sheets.
2. Keep it only if there are fewer lane exits. Laps count second: a fast car outside the lane gets nothing.
3. Check that the road finder did not get worse on the real videos (`tools.overlay`, `test_golden_frames`).
4. On the real car, change only what was measured: turning circle, delay, speed.

Example: how far ahead the car aims (`lookahead_cm`). 10 runs of 26 s for each value, at 80%, on 6 sheets,
with turning circles of 16, 20 and 22 cm:

| Aim | Lane exits | Seconds outside | Laps per minute |
| --- | --- | --- | --- |
| 6.0 cm | 7 | 4.4 | 5.65 |
| **6.5 cm** | 11 | 4.7 | **5.79** |
| 7.0 cm | 10 | 24.3 | 5.24 |

We chose 6.5: about as clean as 6.0 and faster.

## Simulator: one minute on `pink_1`

Full camera resolution, 60 s from standing still, turning circle 20 cm, 100% is 47 cm/s.

| Speed limit | Direction | Laps | Typical lap | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- |
| 60% | forward | 5.27 | 11.3 s | 0 | 0 |
| 60% | reversed | 5.25 | 11.3 s | 0 | 0 |
| 80% | forward | 6.13 | 9.8 s | 0 | 0 |
| 80% | reversed | 6.12 | 9.8 s | 0 | 0 |
| 100% | forward | 6.51 | 9.2 s | 0 | 0 |
| 100% | reversed | 6.53 | 9.1 s | 0 | 0 |

In real time, through the real link code to a simulated car over UDP (`--fake`, half resolution):
6.06 laps at 80% and 5.63 at 70%, with no picture outside the lane.

Repeat it: `python -m tools.sim_race --speed 80`, and with `--reverse`. For many runs at once, at half
resolution: `python -m tools.race_benchmark`. At half resolution the margin is thin: at 60% and 80% one
direction had 1 or 2 short lane exits in a minute, at 70% and 75% none.

## What the results depend on

**Pencil under the marker.** On our own track the car lost the road because of the pencil sketch. So the
simulator can draw such a sketch too (`python -m tools.sim_race --pencil 1`): 0.5 mm wide and 0.6 dark, a little
more than on our track. 25 s from standing still, sheets 1, 2 and 3, on 27 December:

| Speed limit | Before: laps | Lane exits | Backed up | Now: laps | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- | --- |
| 40% | 1.15, 1.05, 0.48 | 2, 2, 4 | 1, 2, 5 | 1.51, 1.51, 1.51 | 0, 0, 0 | 0, 0, 0 |
| 60% | 0.78, 0.72, 0.23 | 5, 4, 8 | 4, 4, 4 | 2.19, 2.20, 2.19 | 0, 0, 0 | 0, 0, 0 |
| 80% | 0.18, 0.95, 0.69 | 3, 3, 3 | 3, 4, 5 | 2.54, 2.55, 2.55 | 0, 0, 0 | 0, 0, 0 |

Two things changed. A line must be dark and thick enough (`src/perception/ink.py`). And one bad picture does not
make the car forget the road beside it any more (`_believable` in `src/control/race_driver.py`). On the five
course videos the road is found in 96.6% of 270 pictures, about as often as before (95 to 96%).

**The turning circle.** This is the biggest risk. The middle line of the `pink_1` U-turns is a half
circle about 18 to 20 cm wide.

| Circle | What happens in the simulator |
| --- | --- |
| 16 to 20 cm | 5 to 6.5 laps a minute, no lane exits at full resolution |
| 22 cm | 5 to 5.8 laps a minute, with 2 to 4 short lane exits in 26 s |
| 24 to 26 cm | about 3 laps a minute (measured before the aim was tuned). It leaves the lane and has to back up |
| 31 cm | 1 to 2 laps a minute, with many lane exits (also before) |
| over 27 cm | no line at all stays in the lane going forward, for any driver |

Our first car measured 31 cm left and 44.5 cm right. We think it is faulty, and assume 20 cm for a
healthy one. **That must be measured on the car that races.** In a video of the course, the same kind of car drives
a similar white track in about 17.5 s a lap, so U-turns like these are possible.

**The delay.** We believe 0.12 s. If the real one is 0.20 s and we do not know it, there were 4 lane exits in
30 s. If we believe a longer delay than the real one, the car is slower but stays in: so when in doubt, guess high.

**Other sheets.** On 6 random sheets at 60% (36 s each, aiming 7 cm ahead) it drove 4.1 to 5.3 laps a minute.
Three had no lane exits, the others 2 to 6. Sheets with a U-turn tighter than the car's own circle cause lane exits.

## Real videos

Five videos of the course, 5,268 pictures. The share of pictures in which the road was found, on every 4th
picture before and after the fix of 26 December, and on all pictures with the final program:

| Video | Before | After | Final, all pictures | Wheel and speed set |
| --- | --- | --- | --- | --- |
| 4 | 70% | 88% | 88% | 99% |
| 5 | 67% | 94% | 95% | 99% |
| 6 | 80% | 99% | 98% | 100% |
| 7 | 67% | 99% | 100% | 100% |
| 8 | 63% | 98% | 97% | 100% |

"Found" is not the same as "right". So we also measured how far the middle of the road is from the dashes. In the
worst tenth of the pictures it was over 9 to 11.5 cm, which is the wrong side of a border. Now it is
3.1 to 4.1 cm. The typical distance fell from 2.2 to 4.9 cm, to 1.3 to 2.2 cm. In video 4 the car lies on
its side at the end, where there is no road to find.

Time to decide: about 20 ms for a picture of full size, 33 ms for the slowest 5%, on a cloud machine. A new picture
comes every 40 ms.

## Video that is cut, and learning the track

Our real video freezes now and then. The old program sent nothing while it waited for a picture, so the car
stopped after 0.15 s, and after 0.3 s a person had to press G. Now it goes on by memory. Simulator, 40 s, circle
20 cm, half resolution, 10 to 13 random cuts of 0.2 to 0.9 s (`tools.sim_race --cuts`), in laps a minute:

| Cuts | Old, 50% | New, 50% | Old, 70% | New, 70% |
| --- | --- | --- | --- | --- |
| 0 | 3.94 | 4.33 | 4.99, 1 exit | 5.40, 1 exit |
| 1 | 3.45, 2 exits | 4.27 | 0.51, got lost | 5.40 |
| 2 | 3.95 | 4.33 | 4.67, 2 exits | 5.27, 2 exits |
| 3 | 4.01 | 4.33, 1 exit | 3.76, 5 exits | 5.53 |
| Times a person pressed G | 8 to 12 | **0** | 8 to 12 | **0** |

In real time through the real link code, 60%, 44 s: 13 cuts, 3.3 laps, none of them stopped the car, 7 pictures
over the line. At 60% some other random cuts were worse, with up to 3 exits in 45 s: a cut in a U-turn still hurts.

**What learning gives.** Without cuts a lap at 80% is hardly faster after learning (about 9.6 instead of 9.8 s),
because at this speed the camera already sees far enough. Its use is during cuts: with the same cuts it was mostly as
good or a little better than without it.

**Speed measured from the dashes.** The settings say 47 cm/s. A simulated car of 35, 60 and 75 cm/s was measured as
0.74, 1.28 and 1.60 of that (true: 0.74, 1.28, 1.60).

The one-minute runs at full resolution were repeated with the new driver, no exits: 60% 5.33 and 5.29 laps, 80%
6.18 and 6.17 (forward and reversed).

## Our own car, and the simulator with the same settings

The recorded race of 27 December ([race 1](../races/real-car-1)): white board, 40%, 5 laps in the first minute, laps of 10.0
to 12.7 s.

The simulator with the settings of that race (`configs/real.yaml`), and a car that does 85 cm/s at 100% and has a
delay of 0.23 s. 25 s from standing still (too short to see rare mistakes):

| Track | Speed limit | True circle | Laps | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- |
| `white_1` | 40% | 20 cm | 2.04 | 0 | 0 |
| `white_1` | 40% | 23 cm | 2.00 | 0 | 0 |
| `white_1` | 50% | 20 cm | 2.15 | 0 | 0 |
| `pink_1` | 40% | 20 cm | 2.05, reversed 2.07 | 0 | 0 |
| `pink_1` | 50% | 20 cm | 2.17 | 0 | 0 |
| `pink_1` | 40% | 23 cm | 0.55, reversed 0.55 | 1, reversed 4 | 6, reversed 4 |

About 12 s a lap on the white board, like the real car. So the simulator is now a fair guide for speed.
The car believes it turns in a circle of 21 cm. If the real one needs 23 cm, the white board still works
and `pink_1` does not.

**Why 21 cm.** We first believed 26 cm, and the wheel of the real car swung from side to side on a straight, more each time.
In the simulator the same happens when the car turns more sharply than believed. With 21 cm it stopped, in the
simulator and in the next real race.

The road finder of this version on the five course videos, every 4th picture (1,319): found in 88%, 94%, 99%, 100% and
98%. As good as in the table above.
