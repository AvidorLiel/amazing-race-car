# Tuning and benchmark

All numbers were measured on 26 and 27 December 2026. "Simulator" means the driver saw only simulated camera
pictures. The true position was used only for counting. The simulator draws with the camera angle that was measured on
27 December, unless it says otherwise. Except in the sections [Our own car](#our-own-car) and [Backing up](#backing-up), the simulated car backed up at up to 30 cm/s, which
is faster than ours. That matters only for races in which it backed up.

## How we "train"

There is no learned model. Training means choosing the numbers in `configs/race.yaml`:

1. Change one number. Run the same laps in the simulator, both directions, and other random sheets.
2. Keep it only if there are fewer lane exits. Laps count second: a fast car outside the lane gets nothing.
3. Check that the road finder did not get worse on real pictures: the course videos and our own drives
   (`tools.overlay`, `test_golden_frames`).
4. On the real car, change only what was measured: camera angle, turning circle, delay, speed.

Example: how far ahead the car aims (`lookahead_cm`). 10 runs of 26 s for each value, at 80%, on 6 sheets,
with turning circles of 16, 20 and 22 cm (26 December, still with the guessed camera angle):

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
| 60% | forward | 5.31 | 11.2 s | 0 | 0 |
| 60% | reversed | 5.29 | 11.2 s | 0 | 0 |
| 80% | forward | 6.16 | 9.7 s | 0 | 0 |
| 80% | reversed | 6.14 | 9.7 s | 0 | 0 |
| 100% | forward | 6.16 | 9.1 s | 2 | 1 |
| 100% | reversed | 6.55 | 9.1 s | 0 | 0 |

At 100% the car is at its limit: one of the two runs left the lane. We race at 80% or less.

In real time, through the real link code to a simulated car over UDP (`--fake`, half resolution), measured on 26 December:
6.06 laps at 80% and 5.63 at 70%, with no picture outside the lane.

Repeat it: `python -m tools.sim_race --speed 80`, and with `--reverse`. For many runs at once, at half
resolution: `python -m tools.race_benchmark`.

## What the results depend on

**Pencil under the marker.** On our own track the car lost the road because of the pencil sketch. So the
simulator can draw such a sketch too (`python -m tools.sim_race --pencil 1`): 0.5 mm wide and 0.6 dark, a little
more than on our track. 25 s from standing still, sheets 1, 2 and 3, on 27 December:

| Speed limit | Before: laps | Lane exits | Backed up | Now: laps | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- | --- |
| 40% | 1.15, 1.05, 0.48 | 2, 2, 4 | 1, 2, 5 | 1.51, 1.50, 1.51 | 0, 0, 0 | 0, 0, 0 |
| 60% | 0.78, 0.72, 0.23 | 5, 4, 8 | 4, 4, 4 | 2.18, 2.18, 2.19 | 0, 0, 0 | 0, 0, 0 |
| 80% | 0.18, 0.95, 0.69 | 3, 3, 3 | 3, 4, 5 | 2.54, 2.53, 2.54 | 0, 0, 0 | 0, 0, 0 |

Two things changed. A line must be dark and thick enough (`src/perception/ink.py`). And one bad picture does not
make the car forget the road beside it any more (`_believable` in `src/control/race_driver.py`).

**The turning circle.** The middle line of the `pink_1` U-turns is a half circle about 18 to 20 cm wide. One run of
26 s at 60% and one at 80% for each circle:

| Circle | Laps a minute | Lane exits | Backed up |
| --- | --- | --- | --- |
| 16, 18, 20 and 22 cm | 5.2 at 60%, 6.0 to 6.2 at 80% | 0 | 0 |
| 24 cm | 3.5 and 4.1 | 5 and 6 | 2 and 2 |
| 26 cm | 3.3 and 3.3 | 4 and 3 | 3 and 3 |
| 31 cm | 1.7 and 0.9 | 5 and 2 | 6 and 4 |
| over 27 cm | no line at all stays in the lane going forward, for any driver | | |

Our own car turns in 27.5 cm to the right and about 39 cm to the left, so `pink_1` is too tight for it. In a video of the
course, the same kind of car drives a similar white track in about 17.5 s a lap, so there are cars that can.

**The delay.** The ideal car has 0.12 s. If the real one is 0.18 s and we do not know it, the car leaves the lane at 60%. At
50% and 55% it does not on `pink_1`, and once on another sheet. Our own car was measured: 0.21 s. If that is really 0.15 or 0.27, it still stays in the lane on both of
our boards at 40%.

**Other sheets.** On 6 random sheets at 60%, 36 s each, it drove 5.2 to 5.3 laps a minute and never left the lane.

**The camera angle.** The settings say 3.5 degrees up. What if the camera really looks somewhere else? Our car,
40%, 25 s:

| True angle | `white_1`: laps a minute | Lane exits | `pink_2`: laps a minute | Lane exits |
| --- | --- | --- | --- | --- |
| 5.5 up | 5.10 | 0 | 6.77 | 0 |
| 4.5 up | 4.98 | 0 | 6.38 | 0 |
| 2.5 up | 4.43 | 0 | 5.71 | 0 |
| 1.5 up | 3.83 | 0 | 3.71 | 3 |
| 0.5 up | 3.75 | 0 | 2.09 | 6 |
| 0.5 down | 3.13 | 4 | 2.84 | 6 |

So an error of one degree does no harm, and two degrees can. `tools.camera_angle` measures it from any recorded
drive. In four drives of ours it was 3.2, 3.4, 3.6 and 4.1 up. In the five course videos it was 0.3 to 0.6 down. So **another
car must be measured first**.

## Real videos

Five videos of the course, recorded by other cars: 5,268 pictures. The share of pictures in which the road was found, in the
first program, after the fix of 26 December, and today (27 December):

| Video | Before (every 4th picture) | 26 December, all pictures | Today, all pictures | Today, sure enough to drive by it (every 4th) |
| --- | --- | --- | --- | --- |
| 4 | 70% | 88% | 90% | 88% |
| 5 | 67% | 95% | 98% | 96% |
| 6 | 80% | 98% | 99% | 97% |
| 7 | 67% | 100% | 99% | 99% |
| 8 | 63% | 97% | 99% | 99% |

"Found" is not the same as "right". On 26 December we also measured how far the middle of the road is from the dashes. In the
worst tenth of the pictures it was over 9 to 11.5 cm before the fix, which is the wrong side of a border, and 3.1 to 4.1 cm
after it. In video 4 the car lies on its side at the end, where there is no road to find.

Time to decide, on pictures of our own drives in full size: about 20 ms, and in 95% of the pictures under 27 ms, on a cloud
machine. A new picture comes every 40 ms, or 55 ms in our drives.

## Video that is cut, and learning the track

Our real video freezes now and then. The old program sent nothing while it waited for a picture, so the car
stopped after 0.15 s, and after 0.3 s a person had to press G. Now it goes on by memory. Simulator, 40 s, circle
20 cm, half resolution, 10 to 13 random cuts of 0.2 to 0.9 s (`tools.sim_race --cuts`), in laps a minute. The first line has
no cuts:

| Seed of the cuts | Old, 50% | New, 50% | Old, 70% | New, 70% |
| --- | --- | --- | --- | --- |
| no cuts | 3.94 | 4.45 | 4.99, 1 exit | 5.66 |
| 1 | 3.45, 2 exits | 3.69, 2 exits | 0.51, got lost | 5.31 |
| 2 | 3.95 | 4.32 | 4.67, 2 exits | 4.67, 1 exit |
| 3 | 4.01 | 4.27, 1 exit | 3.76, 5 exits | 5.40 |
| Times a person pressed G | 8 to 12 | **0** | 8 to 12 | **0** |

A cut in the middle of a U-turn still hurts: the car drives on by memory, and the memory of its own motion is not exact.

**What learning gives.** Without cuts a lap at 80% is hardly faster after learning (about 9.6 instead of 9.8 s),
because at this speed the camera already sees far enough. Its use is during cuts: with the same cuts it was mostly as
good or a little better than without it (26 December).

**The car measures its own speed.** The settings say 47 cm/s. A simulated car of 35, 60 and 75 cm/s was measured as
0.76, 1.25 and 1.57 of that after 20 s (true: 0.74, 1.28, 1.60). With our own car and late pictures: 0.58 to 0.62 (true 0.53), 0.87
(true 0.82) and 1.16 to 1.17 (true 1.12). A little too high is the safe side. On the recordings of our four drives it says
34, 32, 20 and 19 cm/s, and a slow, careful measurement from all the pictures says 34, 32, 20 and 18.

In class that was not good enough. The room is full of chairs and people behind the board, and the Wi-Fi holds pictures up. What
the program believed on the recordings of 27 December, from 6 s after the start on, as cm/s at 100%:

| Drive | [Calibration](../real-car.md) after the drive | Believed, before | Believed, now |
| --- | --- | --- | --- |
| 15:20 | 73 | 61 to 94 | 65 to 77 |
| 17:00 | 71 | 48 to 77 | 73 to 79 |
| 18:05 | 67 | 62 to 72 | 64 to 77 |

At 17:00 it believed only 48 to 60 in the first 20 s. A car that is faster than it thinks turns too late, and in those laps
it left the lane. Now it compares pictures that are further apart, and only the lines near our own road
([control-loop.md](../control-loop.md)). In the simulator, with pictures as late as in our race, ten short drives were measured as 0.93
to 1.04 of the true speed, before as 1.01 to 1.24. The races there did not change: 6 exits in 24 races of 14 s, before 5. On the
real car this was not tried yet.

## The zigzag of 27 December

In our drive of 17:00 the car went around the board, but it swung from side to side the whole time, also on the straight.
The wheel changed side 1.1 to 1.4 times a second. In the good race of the night it was 0.3 to 0.9. The road was marked
correctly in the pictures, so the problem was the steering.

The pictures also show how much the car turned after each command. With half a turn of the wheel it turned about 1.5 times as
much as the settings said, as if its wheels could turn 19 degrees to the left and 22 to the right, and not 11.6 and 16.2.
So every correction was too strong. And the wheels answer only after 0.2 s, so the car was already on the other side
when the next correction came.

So only these two numbers changed, in `configs/real.yaml`: 18 and 20 degrees, between full lock and half. A simulated car
that turns 19 and 22 degrees, white board, 40%, late pictures, 12 s each, two drives in each direction:

| Settings | The wheel changes side, times a second | Lane exits | Backed up | Laps |
| --- | --- | --- | --- | --- |
| 11.6 and 16.2, before | 1.00, 1.08, 0.83, 0.83 | 2 | 0 | 1.09 to 1.13 |
| 18 and 20, now | 0.25, 0.33, 0.17, 0.00 | 0 | 0 | 1.03 to 1.06 |

Some of these changes are needed: the board has bends to both sides. `test_the_car_of_the_afternoon_does_not_zigzag` keeps it so.
Aiming farther ahead (`lookahead_cm: 8`) calmed the car too. But then a fast simulated car left the lane in a bend, so it stays at 6.5.

### Second try: gentle corrections

This was not enough: with these two numbers the real car still swung, and left the road. So we filmed a drive from above
with a phone, and measured the real car in that video, with the size of the board as the ruler:

| | Settings until then | In the video |
| --- | --- | --- |
| Speed at 40% | 34 cm/s | **26 cm/s** |
| Full lock to the left and to the right | 18 and 20 degrees | **18.3 and 21.3 degrees** |
| Wheel at 50% | straight | **3 degrees to the right** |
| Swing on the straight | | nose 20 to 25 degrees to each side, 2 to 3 cm off the middle |

The last line is the problem. The picture shows the car as it was, and the wheels answer about a quarter of a second later:
7 cm of driving. A strong correction has turned the car too far by then, so it needs one to the other side.

Now the driver prefers to turn just as the road turns (`gentle` in `configs/race.yaml`). A small mistake gets a small
correction, and only a car that is about to leave the lane turns hard. For a car that is 1 cm off, the wheel moved 21% before,
and does not move at all now. For 2 cm and a nose 10 degrees off it was 72%, and is 37%.

A test in the simulator: the car is on the long straight of the white board, pushed 25 degrees aside, four times in each line.
How far does its nose still swing 1.6 s later? The later pictures and the sharper car stand for what we do not know exactly.

| The car | Pictures | Before | Now |
| --- | --- | --- | --- |
| as measured | on time | 2 degrees | 2 degrees |
| as measured | 0.08 s later | 9 degrees | 3 degrees |
| turns 25% sharper | on time | 3 degrees | 3 degrees |
| turns 25% sharper | 0.08 s later | 15 degrees, 5 lane exits | 6 degrees, 2 lane exits |

Three more changes make the answer quicker or more exact: the command leaves before the picture is drawn, Windows is asked for
exact short waits (it rounded every one up to 15.6 ms), and the clock is exact too (it moved in the same steps).
**Not driven yet on the real car.**

## Our own car

The simulated races of this section were driven with the numbers of the night: 11.6 and 16.2 degrees.

The recorded race of 27 December ([race 1](../races/real-car-1)): white board, 40%, 5 laps in the first minute, laps of 10.0
to 12.7 s, 11.2 s on average.

The simulator with everything that we measured on that car ([how](../real-car.md)): camera, turning circles, delay, 18 pictures
a second. 60 s from standing still, clockwise. Repeat it: `python -m tools.sim_race --our-car --track white_1 --speed 40`.

| Board | Speed limit | Laps in 60 s | Typical lap | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- |
| `white_1`, our white board | 40% | 5.37 | 11.1 s | 0 | 0 |
| `white_1` | 50% | 5.78 | 10.1 s | 0 | 0 |
| `pink_2`, our pink board | 40% | 6.96 | 8.5 s | 0 | 0 |
| `pink_2` | 50% | 7.35 | 8.0 s | 0 | 0 |
| `pink_1`, two tight U-turns | 40% | 0.38, then it gave up. Reversed 1.30 | 29 s | 3, reversed 10 | 4, reversed 9 |

The same with `--late 1`, pictures that come late as in race 1:

| Board | Speed limit | Laps in 60 s | Typical lap | Lane exits | Backed up |
| --- | --- | --- | --- | --- | --- |
| `white_1` | 40% | 5.16 | 11.5 s | 0 | 0 |
| `white_1` | 50% | 5.71 | 10.2 s | 0 | 0 |
| `pink_2` | 30% | 5.95 | 10.1 s | 0 | 0 |
| `pink_2` | 40% | 6.73 | 8.9 s | 0 | 0 |
| `pink_2` | 50% | 7.12 | 8.3 s | 0 | 0 |

The car turns more sharply to the right, so it drives clockwise. On `pink_2` the other way around it makes only 2.5 laps a
minute, and leaves the lane 39 times in 8 races of 25 s (with late pictures, and [backing up](#backing-up) at 10 cm/s).

## Why the car corrected itself for no reason

On 27 December the car drove well for a while, but often it stopped and backed up in the middle of the road. In [four recorded
drives](../testing.md#races-on-the-real-car) it stopped 77 times, and most of these times it was inside the road. The [camera angle](../real-car.md) in the settings was
wrong, so the car believed that it had left the road.

**The same pictures, the new driver.** All pictures of these drives were given to today's driver, one by one, at the times when they
came:

| Drive | Board | Stops in the real drive | Places where today's driver would stop |
| --- | --- | --- | --- |
| [race 1](../races/real-car-1) | white | 9 | 1, after the 9 laps, when the car was on the border |
| [race 2](../races/real-car-2) | white | 9 | 0 |
| [race 3](../races/real-car-3) | white | 17 | 0 |
| [race 4](../races/real-car-4), its 8 laps | pink | 25 | 2, for one picture each |
| race 4, after the 8 laps, with a gap of 44 s in the video | pink | 17 | 6 |

We looked at these 9 places. In 5 the car was outside the road or on the border, and in 2 a person held it in the air. In the other
2, in the 8 laps of race 4, it was close to a border and faced it.
The pictures stay the same whatever the driver decides, so this shows what it sees, not where it would go.

**What it sees.** On 3,469 of the 15,798 pictures of these drives, spread over all of them, before and after:

| | race 1 | race 2 | race 3 | race 4, pink |
| --- | --- | --- | --- | --- |
| Not sure enough to drive by the road | 22% → 1.8% | 18% → 1.6% | 35% → 0.7% | 34% → 4.0% |
| Yellow line more than 1.5 cm beside the dashes | 1.6% → 0 | 1.7% → 0 | 3.3% → 0 | 6.4% → 0 |

**In the simulator, with the measured camera and car**, 40%, 25 s:

| Board | Before: laps a minute | Exits | Stops | After: laps a minute | Exits | Stops |
| --- | --- | --- | --- | --- | --- | --- |
| `white_1` | 4.4 | 1 | 2 | 4.6 to 4.8 | 0 | 0 |
| `pink_2` | 1.6 | 1 | 7 | 6.0 | 0 | 0 |

## Late pictures, and a battery that is full or tired

On the pink board the same program sometimes worked and sometimes did not. The recordings showed two things that the
simulator did not have:

1. **The speed changes.** The same command, 40%, drove the car at 34, 32, 20 and 18 cm/s in four recorded drives, probably
   because of the battery. The settings said 28. The program did measure its speed, but only from dashes and only when the
   pictures came evenly. In race 1 its first correction came after 21 s.
2. **Pictures come late.** In race 1 the Wi-Fi held pictures up more than 100 times while the car drove, for over 0.12 s. The first
   picture after such a gap is an old one. Usually it showed only 1.4 cm of driving in 0.14 s, and the next picture, 0.03 s
   later, showed 2.8 cm more. In the simulator, this made the car believe that it was in another place, so it stopped and
   backed up.

Now the simulator has both: `--late` holds the pictures up at the same moments as in race 1, and `--full-speed` sets what the
car really drives at 100%. Each line is 8 races of 25 s with our own car, each with another piece of race 1, 40%, clockwise. 38
cm/s is a little more than in our fastest drive:

| Board | It really drives | Before: laps a minute | Exits | Backed up | Now: laps a minute | Exits | Backed up |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pink_2` | 18 cm/s | 4.2 | 0 | 0 | 4.3 | 0 | 0 |
| `pink_2` | 28 cm/s | 6.0 | 1 (in 1 race) | 0 | 6.0 | 0 | 0 |
| `pink_2` | 38 cm/s | 3.7 | 50 (in 8 races) | 43 | 7.1 | 0 | 0 |
| `white_1` | 18 cm/s | 3.2 | 0 | 0 | 3.2 | 0 | 0 |
| `white_1` | 28 cm/s | 4.8 | 0 | 0 | 4.6 | 0 | 0 |
| `white_1` | 38 cm/s | 5.7 | 6 (in 3 races) | 5 | 5.4 | 0 | 0 |

What we changed ([how it works](../control-loop.md)):

- After a gap the program takes the newest picture, and not the first one.
- The driver follows its own motion in small steps. Before, after a gap, the newest command counted for the whole gap.
- The speed is measured from all the lines in the picture.

Repeat one race: `python -m tools.sim_race --our-car --track pink_2 --speed 40 --late 1 --full-speed 95`.

## Broken pictures

One short drive of 27 December ended off the board. Right after G the Wi-Fi lost parts of the video, the pictures were smeared for
more than half a second, and the car turned after a road that was not there. Now the program finds such pictures and drives on by
memory until a good one comes ([how](../control-loop.md)).

**Does it find them?** In about 25,000 pictures from our drives and from other cars of this model, whole pictures had up to 3% too many
jumps on the borders between the blocks, and broken ones 4.4% to 17%. The limit is 4%. In that short drive it rejects 23 of 104
pictures. In the recorded race of 9 laps, none.

**Does it help?** The simulator breaks the pictures for 0.3 to 0.9 s every few seconds (`--broken`), on top of the late ones. Each
line is 8 races of 25 s with our own car, 40%, clockwise:

| Board | Before: laps a minute | Exits | Backed up | Now: laps a minute | Exits | Backed up |
| --- | --- | --- | --- | --- | --- | --- |
| `white_1` | 4.4 | 5 (in 4 races) | 10 | 4.8 | 0 | 6 |
| `pink_2` | 5.3 | 16 (in 8 races) | 15 | 6.4 | 1 (in 1 race) | 1 |

Repeat one race: `python -m tools.sim_race --our-car --track pink_2 --speed 40 --late 1 --broken 1`.

## Backing up

The recordings showed one more thing. To back up, the program always sends the same command, 35%. But our car then drives backward at 4 to
16 cm/s, mostly 9 (64 times in four drives), and the program thought 30. So it believed that it was back on the road when it was not,
stopped again at the same place, and after three tries it gave up (`lost`).

Now the driver compares the pictures also while it backs up, so it knows how far it really came. And after backing up a wheel may still be
a little over the border while the car turns back. Only if it gets worse, it stops again.

Our own car, 40%, late pictures, 4 races of 25 s for each line. The simulated car backs up at the given speed. These are the directions
in which our car cannot drive without backing up:

| Board | It backs up at | Before: laps a minute | Seconds `lost` | Now: laps a minute | Seconds `lost` |
| --- | --- | --- | --- | --- | --- |
| `pink_2`, counterclockwise | 5 cm/s | 0.6 | 17.1 | 2.3 | 0 |
| `pink_2`, counterclockwise | 10 cm/s | 0.5 | 17.4 | 2.7 | 0 |
| `pink_2`, counterclockwise | 16 cm/s | 1.0 | 12.9 | 2.4 | 0 |
| `pink_1`, clockwise | 5 cm/s | 1.0 | 8.5 | 0.9 | 8.8 |
| `pink_1`, clockwise | 10 cm/s | 0.9 | 12.0 | 1.4 | 1.7 |
| `pink_1`, clockwise | 16 cm/s | 0.9 | 11.0 | 2.4 | 0 |
| `pink_1`, counterclockwise | 10 cm/s | 0.6 | 16.0 | 1.7 | 0 |

So a car that backs up slowly now goes on instead of giving up, except on the tightest board at the slowest speed. It still leaves the lane
there, 2 to 6 times in 25 s. **The right direction and the right car matter more:** clockwise on `white_1` and `pink_2`, it does not
have to back up at all.

**On the real car the new version was not driven yet.** That is the next thing to do.

## A car that stands beside its road

On 27 December the car sometimes backed up and still stood outside the border. Then it did not find the road any more, or
followed the strip between the border and the edge of the board. In both cases it saw the road well, but on the other side of a border,
and it was made to ignore every road there: usually that is the next lane.

Now it tells the two apart: a road with dashes right behind one border, near the road that it remembers, is the one it left. And the floor of
the room is not taken for a road any more. We put a simulated car beside the roads of `pink_2`, at 492 places near the borders, and counted how
often it believed in a road that is not on the board (`tests/test_road.py`). On a gray, a wooden and a dark floor it was 11 or 12 times, now it
is once at most. On a white floor it was and is never.

Then we let the simulated car drive, and after 2.5 s put it 6.5 to 14 cm from the middle of its road, turned by up to 85 degrees. 24 places,
the same for both versions:

| Version | Back on the road and driving | Fell off the board | Drove the wrong way | Stood still |
| --- | --- | --- | --- | --- |
| Before | 19 | 4 | 1 | 0 |
| Now | 21 | 2 | 0 | 1 |

When the car turns hard by mistake for 0.3 to 0.8 s, this does not help: with both versions it fell off in 11 of 24 cases, mostly before the
mistake was over. So the car must not get that far, and that is what the gentle corrections are for.
