# Driving the real car

Do the [setup](simulator.md) first, while you still have internet. Then join the car's Wi-Fi.
Commands start with `.venv\Scripts\python`. Add `--fake` to any of them to practice without a car.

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

Turning circle to steering angle: `angle = atan(2 * 4.0 / diameter_cm)`, in degrees. Put it in
`max_steer_left_deg` and `max_steer_right_deg` in the `car` part of `configs/real.yaml`. 20 cm is about
22 degrees. That part holds what differs between the real car and the simulated one.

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
  the car add their own delay. The whole delay, from the camera to the wheels, was 0.23 s in two recorded drives.

The numbers 142-148 and 32/224 were measured on the same model by
[mobilcar](https://github.com/Haim-Barby/mobilcar) and [matala-4](https://github.com/Aaronxx2/matala-4),
two other teams of this course. Only these facts were taken from them, no code.

## Borders, and getting back on the road

`-m tools.car drive --race --speed 55` follows the middle between the two black borders. The road
is painted green and its borders red. `--camera` is the older driver, which follows the dashes.

With both, a car that leaves the road or loses sight of it stops, backs up at most 14 cm, and tries
again, at most 3 times in a row. Then it stands still with `lost`. It cannot see behind it, so keep
the space behind the sheet clear. Settings: `configs/recovery.yaml`. To turn driving backward off,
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
