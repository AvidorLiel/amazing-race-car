# Driving the real car

Do the [setup](simulator.md) first, while you still have internet. Then join the car's Wi-Fi.
Commands start with `python`. Add `--fake` to any of them to practice without a car.

Charge the car first. If it drops off Wi-Fi, Windows quietly returns to another known network
(such as the university's), so look at the Wi-Fi icon before every run.

## First time, in this order

1. **Wheels in the air:** `-m tools.car check`. It saves one camera picture, turns the wheels,
   spins the motor gently and asks what you saw. For each "n" it says which value to change in
   `configs/real.yaml`. The last step goes silent on purpose, to see if the car stops by itself.
   If the motor did not move, `-m tools.car motor` raises the power step by step.
   If there is no video, the program says which part of the connection is broken.
2. **On the floor, about half a meter free ahead:** `-m tools.car latency`. Five short pushes,
   then it prints the value for `command_latency_s` in `configs/real.yaml`.
3. **Turning circle:** `-m tools.car drive`. Press A until the wheel is 0, then W until it moves.
   Measure the circle made by the middle of the rear axle. Repeat with D until the wheel is 100.
4. **By camera:** `-m tools.car drive --race --speed 40`. Check that the road is green and the yellow
   line runs between the borders, then press G.

**Which way around?** The way in which most bends go to the side where the car turns more sharply. The car
in our recorded drives turns more sharply to the right, so it drives clockwise. If a car leaves the road
in every tight bend, turn it around and drive the other way.

**Calibrate.** Two cars of the same model can differ a lot, and so can the battery. So after one drive of about half a minute,
back on the ordinary Wi-Fi, run:

```bash
python -m tools.calibrate
```

It compares the pictures of the last drive with its commands, and prints how fast the car really drove, how far its wheels turn
to each side, and what is straight. Enter saves these four numbers in `configs/my_car.yaml`. From then on they win over
`configs/real.yaml` on this computer, in `tools.car` and on the site. Another car: drive, and calibrate again. To forget
them, delete the file. How it works: [control-loop.md](control-loop.md).

By hand: a circle of 20 cm is a steering angle of about 22 degrees, `angle = atan(2 * 4.0 / diameter_cm)`. The `car` part of
`configs/real.yaml` holds what differs between the real car and the simulated one.

**It swings from side to side on a straight?** Its wheels turn more than the settings say, so every correction is
too strong. Calibrate. If it still swings, raise `gentle` in `configs/race.yaml` from 2 to 3.

## Power and delay

Three things made the first runs slow and late. All were found on 27 December. With the changes the car drove
[9 laps in a row](races/real-car-1):

- **Not enough power.** Byte 128 is stop, and on the floor these cars start to move only at 142-148. We sent
  144 at 50%. That probably explains the car that crawled and stopped after a minute, and the one that never
  started. Now 1% already sends `motor_start_byte` (144). If the picture still does not move, the program adds one step of power every 0.1 s
  until it does, at most 12 (`src/car/start_power.py`).
- **Half of the steering.** We sent 64 to 192, but the wheels turn further up to about 32 and 224.
- **Late video.** FFmpeg decodes with one thread per processor core, and every thread holds back one
  picture. Measured with a 25 fps test video from an RTSP server on the same computer: 0.17 s with 4 cores,
  0.33 s with 8 and 0.49 s with 12. Now there is one thread, and it takes 0.05 s. The camera and the Wi-Fi of
  the car add their own delay. The whole delay, from the camera to the wheels, was 0.21 s in two recorded drives.

The numbers 142-148 and 32/224 were measured on the same model by
[mobilcar](https://github.com/Haim-Barby/mobilcar) and [matala-4](https://github.com/Aaronxx2/matala-4),
two other teams of this course. Only these facts were taken from them, no code.

## Camera angle and turning circles, measured from our own drives

A recorded drive is also a measurement. On 27 December the car often braked and backed up in the middle of the
road, and the recordings showed why: the camera angle in the settings was a guess, and it was wrong.

| What | How we measured it | Was | Is |
| --- | --- | --- | --- |
| Tilt | On a straight the two borders are parallel, so in the picture they meet at the horizon. That was 39 pixels below the middle | 1.5 degrees up | 3.5 degrees up |
| Zoom (focal length) and height | The road is 12 cm wide by hand. And from one picture to the next, all lines on the floor must move together, like one stiff drawing | 557 pixels, 3.1 cm | 632 pixels, 3.18 cm |
| Turning circle, right | How much that drawing turns for each centimeter, with the wheel at 100 | 21 cm (guess) | 27.5 cm |
| Turning circle, left | The same, with the wheel at 0 | 21 cm (guess) | 37 to 45 cm, in four drives |
| Both, in the afternoon | The same, and also with half a turn of the wheel | | 26 cm left, 25 cm right. Half a turn did more: like 23 and 20 cm |
| Delay | The time from a change of the wheel command until the picture turns | 0.23 s | 0.18 to 0.21 s, in four drives |
| Speed at 40% | How far that drawing moves in a second | 28 cm/s (estimate) | 34, 32, 20 and 18 cm/s, in four drives |
| Speed backward, at 35% | The same, 64 times that it backed up | 30 cm/s (guess) | 4 to 16 cm/s, mostly 9 |

With the wrong angle everything looked about a quarter nearer than it is, and the road 8 to 9 cm wide. So the dashes
seemed too close to the borders and were ignored, the yellow line jumped from side to side, and the car believed that
it had left the road. The results before and after: [benchmark/race.md](benchmark/race.md).

**The speed changes from drive to drive** with the same command, probably with the battery. So the car measures its own speed in
the first two meters of every drive.

**Another car, or a camera that moved.** The same model can differ by degrees: in five videos of the course, from other cars,
the camera looks 0.3 to 0.6 degrees down. One degree of error does no harm, two can. So measure it from the last drive. It
needs a few seconds on a straight:

```bash
python -m tools.camera_angle
```

It prints the angle, and what to write in `configs/sim.yaml` if the settings do not fit. Without a drive: run `drive --race`, do not
press G, push the car slowly by hand along a straight for 10 seconds, and press Q.

## Borders, and getting back on the road

`-m tools.car drive --race --speed 55` follows the middle between the two black borders. The road
is painted green and its borders red. `--camera` is the older driver, which follows the dashes.

With both, a car that leaves the road or loses sight of it stops, backs up, and tries again, at most 3
times in a row. Then it stands still with `lost`. It cannot see behind it, so it backs up no farther than
8 cm behind the farthest place it reached, all tries together. That is its own estimate: the real way can be
longer, so keep more space clear. A wheel a little over
the line is no reason to stop, if the car sees the road and the way ahead leads back onto it. Settings:
`configs/recovery.yaml`. To turn driving backward off,
set `max_reverse_pct: 0` in `configs/real.yaml`. In `commands.csv`, a negative speed is backward.

If the car turns too late, raise `turn_early_s` in `configs/race.yaml` by 0.05 at a time (`--race`).

If the green road or the yellow line follows a pencil line, raise `min_ink` in `configs/driver.yaml` by 0.02 at
a time, up to 0.28. If a marker line is missed, lower it. Marker has about 0.3 or more, pencil mostly less than
0.15.

## Keys

SPACE stop, Q or Esc quit, G go (with `--camera`). By hand: A/D steer, C center, W/S
faster/slower. The video window must be in front, or the keys, SPACE included, do nothing. They also work
while the keyboard is in Hebrew. By hand, the car keeps its last speed until you change it.

Only one program may drive the car. A second one would keep telling it to stop, so it refuses to start.

## What stops the car

- SPACE, Q, closing the window, or a crash of the program.
- No new picture for 1 s (`video_timeout_s`). Before that it goes on by memory, and slows down after
  0.3 s. After the stop it waits for G, unless `resume_s` in `configs/real.yaml` is more than 0: then it
  goes on alone if the pictures are back within that many seconds.
- The driving loop hangs: the stop goes out within about 0.35 s.
- If Wi-Fi drops, our "stop" cannot arrive. Only the car itself can stop then, which is what the
  last step of `check` tests.

Speed never goes above `max_speed_pct` in `configs/real.yaml`.

## What is saved

Each `drive` makes a folder `runs/<time>/`: `raw.mp4`, `overlay.mp4`, `commands.csv`
(`time,frame,wheel,speed`), `telemetry.csv` and copies of the settings. `mode` in the telemetry is
`chain` (dashes), `wall` (half a lane from a solid line), `memory`, `stop` or `manual`.
