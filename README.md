# The Amazing Race

A small RC car that drives itself around a hand-drawn track, using only its own camera.
Exercise 4, Introduction to Software Engineering, Ariel University. By Liel Avidor and Ron Perelman.

![The driver's view of five real videos](docs/media/real-video-overlay.jpg)

*Real videos from the car's camera, floor only. Green: the road we found. Red: its borders.
Yellow: the middle of the road. The commands we would send are above each picture.*

## The problem

The car sends live video over Wi-Fi. A computer must turn every picture into two numbers, **wheel %**
(0 left, 50 straight, 100 right) and **speed %**, so that the car drives as many laps as it can in
one minute without leaving its lane. Nobody touches the controls.

**To pass:** one full lap in less than 60 seconds, inside the lane.

**In scope:** finding the road in the picture, planning speed, steering, a simulator, the link to
the real car, a page for the phone, recording, tests and measurements.
**Not in scope:** a learned model, a map of the track, other cars. Obstacles belong to the later course
project, SketchDrive: [idea](docs/README%20%285%29.md), [SRS](docs/SRS_SketchDrive.pdf).

## Try it in three minutes, without a car

Python 3.11. In the project folder:

```bash
python -m pip install -r requirements.txt
```

```bash
python -m tools.drive --race --speed 80
```

A window shows the car's view and the track from above. Q quits. For the phone page, run this and open
the address it prints:

```bash
python -m tools.dashboard
```

## How it works

```
picture -> seen from above -> road between two borders -> best line and speed -> wheel %, speed %
   ^                                                                                 |
   +------------------------------ the car moves <-----------------------------------+
```

1. **From above.** The picture is flattened to a map of the floor, where 10 pixels are 1 cm.
2. **The road.** Two solid black borders with a dashed line between them. When only one border is in view,
   the dashes tell which side of it is the road.
3. **The line.** From the lines this car is able to drive, choose one that keeps its whole body in the lane.
4. **The speed.** Fast on a straight, and braking before the bend, early enough.
5. **Mistakes.** If the car leaves the road it stops, backs up a little and tries again, at most 3 times.

The details, file by file: [docs/control-loop.md](docs/control-loop.md).

## Results

| What | Result | Where from |
| --- | --- | --- |
| Laps in one minute, `pink_1`, 80% speed | **6.1**, no lane exit, both directions | simulator |
| Same, over the real UDP link code in real time | **6.1**, no lane exit | simulated car |
| Road found in real pictures | **88% to 100%** in 5 videos, 5,268 pictures | real videos |
| **Our own car**, white board, 40% speed | **5 laps in the first minute**, 9 in a row, best lap 10.0 s | [recorded race](docs/races/real-car-1) |

![Our own car driving by itself](docs/media/real-car-race.jpg)

*Our own car, driving by itself. The upper part of the picture is cut out, because people are visible in it.*

![The same driver in the simulator](docs/media/simulation-overlay.jpg)

The simulator results assume a car that turns in a circle of 20 cm. That is an assumption, not a
measurement: see [limits](docs/benchmark/race.md#what-the-results-depend-on). A recorded simulator race is in
[docs/races/simulation](docs/races/simulation): original video, overlay, and `time,frame,wheel,speed`.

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
