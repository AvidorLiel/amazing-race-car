# The Amazing Race

A small RC car that drives itself around a hand-drawn track, using only its own camera.
Exercise 4, Introduction to Software Engineering, Ariel University. By Liel Avidor and Ron Perelman.

![The driver's view of five real videos](docs/media/real-video-overlay.jpg)

*Five real videos of the course, floor only. Green: the road we found. Red: its borders.
Yellow: the middle of the road. The commands we would send are above each picture.*

## The problem

The car sends live video over Wi-Fi. A computer must turn every picture into two numbers, **wheel %**
(0 left, 50 straight, 100 right) and **speed %**, so that the car drives as many laps as it can in
one minute without leaving its lane. Nobody touches the controls.

**To pass:** one full lap in less than 60 seconds, inside the lane.

**In scope:** finding the road in the picture, planning speed, steering, a simulator, the link to
the real car, a page for the phone, recording, tests and measurements.
**Not in scope:** a learned model, a map of the track, other cars. Obstacles belong to the later course
project, SketchDrive: [idea](docs/sketchdrive.md), [SRS](docs/SRS_SketchDrive.pdf).

## Try it in three minutes, without a car

Python 3.11. In the project folder:

```bash
python -m pip install -r requirements.txt
```

```bash
python -m tools.drive --race --speed 80
```

A window shows the car's view and the track from above. Q quits. The web page opens by itself in the
browser, and has a code that a phone can scan (add `--phone`):

```bash
python -m tools.dashboard
```

![The page on a computer and on a phone, with the simulated car](docs/media/dashboard.jpg)

## How it works

```
picture -> seen from above -> road between two borders -> best line and speed -> wheel %, speed %
   ^                                                                                 |
   +------------------------------ the car moves <-----------------------------------+
```

1. **From above.** The picture is flattened to a map of the floor, where 10 pixels are 1 cm.
2. **The road.** Two solid black borders with a dashed line between them. A line that ends inside the picture is
   a dash, one that goes on is a border. When only one border is in view, the dashes tell which side of it is the road.
3. **The line.** From the lines this car is able to drive, choose one that keeps its whole body in the lane.
4. **The speed.** Fast on a straight, and braking before the bend, early enough.
5. **Mistakes.** If the car leaves the road and the way ahead leads back, it drives on slowly. If not, it stops, backs up a
   little and tries again, at most 3 times.

The details, file by file: [docs/control-loop.md](docs/control-loop.md).

## Results

| What | Result | Where from |
| --- | --- | --- |
| Laps in one minute, `pink_1`, 80% speed | **6.1 to 6.2**, no lane exit, both directions | simulator |
| Same, over the real UDP link code in real time | **6.1**, no lane exit | simulated car, 26 December |
| Road found in real pictures | **90% to 99%** in 5 videos of the course, 5,268 pictures | real videos |
| Sure enough of the road to drive by it | **96% to 99%** in 4 drives of our own car, 3,469 pictures | real videos |
| **Our own car**, in class, white board, 40% speed, with the original video | **5 laps in the first minute, about 24 in almost 5 minutes**, and it never backed up. After 11 laps we turned it around by hand, and it drove 12 more in the other direction | [race 6](docs/races/real-car-6) |
| Our own car, white board, 40% speed | **5 laps in the first minute**, 9 in a row, best lap 10.0 s, [no lane exit found](docs/testing.md#races-on-the-real-car) in them | [race 1](docs/races/real-car-1) |
| Our own car, in class, 40% speed, with the original video | 6 laps in a row, **the last 4 in 54 seconds**. In the first two it left the lane and came back alone | [race 5](docs/races/real-car-5) |
| Our own car, three more recorded drives, 40% speed | white board **12 laps in a row**, in 3:49 minutes, pink board **8 in a row**, with many short stops | [race 2](docs/races/real-car-2), [3](docs/races/real-car-3), [4](docs/races/real-car-4) |
| Our own car as we measured it, 40% speed, with pictures that come late as in the real race | white board **5.2**, pink board **6.7** laps in one minute, no lane exit | simulator |

![Our own car driving by itself](docs/media/real-car-race.jpg)

*Our own car, driving by itself. The upper part of the picture is cut out, because people are visible in it.*

**The demo in class, filmed with a phone and seen from above.** Two of the laps, in real time. The car drives alone:

![Our car drives two laps by itself](docs/media/demo-in-class.gif)

[The whole video](https://github.com/AvidorLiel/amazing-race-car/raw/main/docs/races/real-car-6/phone-from-above.mp4) (78 seconds, 3 MB) shows
5 laps in the first minute, with a clock and the number of the lap.

![The same driver in the simulator](docs/media/simulation-overlay.jpg)

*Top: the ideal car on `pink_1`. Bottom: our own car, as we measured it, on our white board.*

The first line of the table is for a car that turns in a circle of 20 cm. Our own car needs 27.5 cm to the right and about 39 cm
to the left, so the U-turns of `pink_1` are too tight for it: see
[what the results depend on](docs/benchmark/race.md#what-the-results-depend-on).

In the night of races 1 to 4 the car often stopped and backed up for no reason. We found
[why](docs/benchmark/race.md#why-the-car-corrected-itself-for-no-reason) in the recordings and fixed it. Races 5 and 6 were driven with the
fixes, and with the same driving code that is in this project now.

Two recorded simulator races, with original video, overlay and `time,frame,wheel,speed`: [the ideal car](docs/races/simulation)
and [our car](docs/races/simulation-our-car).

## Drive the real car

Join the car's Wi-Fi, `WL_FPV_CAR_...`, and first hold the car with its wheels in the air:

```bash
python -m tools.car check
```

```bash
python -m tools.car drive --race --speed 40
```

G starts, SPACE stops. Read [docs/real-car.md](docs/real-car.md) first. On the day of the demo:
[docs/demo.md](docs/demo.md).

## Where everything is

| Asked in Exercise 4 | Here |
| --- | --- |
| Problem and scope | this page |
| Requirements (SRS) | [docs/SRS.md](docs/SRS.md) |
| Review of simulators | [docs/simulator-review.md](docs/simulator-review.md) |
| Our simulator | [docs/simulator.md](docs/simulator.md) |
| Control loop | [docs/control-loop.md](docs/control-loop.md) |
| Overlay on real video | `python -m tools.overlay video.mp4` |
| Tuning and benchmark | [docs/benchmark/race.md](docs/benchmark/race.md) |
| Testing strategy, recorded races | [docs/testing.md](docs/testing.md) |
| Phone app | [docs/dashboard.md](docs/dashboard.md) |
| Live demo | [docs/demo.md](docs/demo.md) |
| Conclusion | [docs/conclusion.md](docs/conclusion.md) |
| Use of AI | [docs/AI_USAGE.md](docs/AI_USAGE.md) |

```
src/perception  picture -> road        src/car       video and commands of the real car
src/planning    road -> speed          src/web       the page for the phone
src/control     road -> wheel          src/recorder  saves every race
src/sim         the simulator          tools         the commands you run
configs         all the numbers        tests         python -m pytest
```
