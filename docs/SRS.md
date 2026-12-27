# Software Requirements Specification: The Amazing Race (Ex4)

Version 1.1, 27 December 2026. Liel Avidor, Ron Perelman.

## 1. Purpose and scope

The system drives a WLtoys 6401 mini RC car around a drawn track by its own camera, with no person
in the loop. It includes a simulator, so that it can be built and tested without the car, and a web page
to run it from a phone. Obstacles are specified separately, in [SRS_SketchDrive.pdf](SRS_SketchDrive.pdf).

| Term | Meaning |
| --- | --- |
| Wheel % | 0 is full left, 50 straight, 100 full right |
| Speed % | 0 stands still, 100 is the strongest command. Negative is backward |
| Lane exit | any corner of the car body crosses a border |
| Lap | the whole center line once, about 310 cm on `pink_1` |
| Turning circle | diameter of the circle at full lock, measured at the middle of the rear axle |

## 2. Users and surroundings

- **Driver:** a student with a laptop or a phone, not necessarily from computer science.
- **Car:** 6.8 x 3.2 cm, axles 4.0 cm apart, camera 3.1 cm above the floor. Video by RTSP, commands by
  UDP, both over the car's own Wi-Fi. While connected, the laptop has no internet.
- **Track:** a sheet of about 70 x 100 cm. Two solid black borders about 12 cm apart with a dashed line
  between them. Pink or white. The shape may change on the day.
- **Computer:** Windows, Python 3.11, no graphics card needed.

## 3. Functional requirements

Priority: M must, S should, C could. Tests are in `tests/`.

| ID | Requirement | Pr. | Checked by |
| --- | --- | --- | --- |
| FR-1 | Read frames from the simulator, the car, or a video file, always the newest one | M | `test_car` |
| FR-2 | Find the road between two borders, and its middle, in one picture | M | `test_road`, `test_golden_frames` |
| FR-3 | Go on when the dashes are uneven or missing, or only one border is visible | M | `test_road` |
| FR-4 | Compute Wheel % and Speed % for every picture | M | `test_race_driver`, `test_overlay` |
| FR-5 | Slow down before a bend and speed up after it | M | `test_speed_profile` |
| FR-6 | Drive a full lap with no person in the loop | M | `test_five_laps`; real car: [races](testing.md#races-on-the-real-car) |
| FR-7 | Work on a track it has never seen, with no map | M | `test_race_driver` (other sheets) |
| FR-8 | Draw the middle in yellow, and Wheel % and Speed %, on simulated, live and recorded video | M | `test_overlay` |
| FR-9 | Save each race: original video, overlay video, and a CSV `time,frame,wheel,speed` with a row per frame | M | `test_five_laps`, `test_car` |
| FR-10 | Simulate the car, its camera and the track, close to the real ones | M | `test_simulator`, `test_car_and_camera` |
| FR-11 | Web page for the phone: start, stop, live picture, speed limit, races | M | `test_dashboard` |
| FR-12 | Measure laps, lap times and lane exits | M | `tools.race_benchmark`, `tools.sim_race` |
| FR-13 | Notice leaving the road, and get back onto it, also from beside it | S | `test_recovery`, `test_golden_frames` |
| FR-14 | Drive by hand | S | `test_dashboard`, `test_car` |
| FR-16 | Learn the track in the first lap, and use it in the next ones | S | `test_lap_memory` |
| FR-17 | Measure its own speed from the pictures, because it changes with the battery | S | `test_speedometer`, `test_lap_memory` |
| FR-18 | Drive on when the pictures come late and unevenly | S | `test_late_video`, `test_car` |
| FR-19 | Do not steer by a picture that lost a part on the way | S | `test_broken_picture`, `test_late_video`, `test_car` |
| FR-20 | The page shows the simulated board from above with the car on it, for each of our boards, and plays the saved races | S | `test_web_board_and_player`, `test_dashboard` |
| FR-21 | A phone or a tablet opens the page by scanning a code from the computer's screen | S | `test_dashboard` |
| FR-15 | A guided check of steering, motor, delay and Wi-Fi of the real car | S | `test_car`, `test_video_check` |

## 4. Quality requirements

| ID | Requirement | Goal | State |
| --- | --- | --- | --- |
| NFR-1 | Pass mark | 1 lap in 60 s, no lane exit | simulator: met. Real car: met, first lap 10.8 s ([race 1](races/real-car-1)) |
| NFR-2 | Race goal | 5 laps in 60 s, no lane exit | simulator: 6.1. Real car: 5, no exit found, one time it backed up ([race 1](races/real-car-1)) |
| NFR-3 | Decide before the next picture | under 40 ms | about 20 ms, and under 27 ms in 95% of the pictures, on pictures of our own drives, on a cloud machine. Not measured on the laptop |
| NFR-4 | No new picture: slow down, then stop | after 0.3 s, and 1 s | `test_car` |
| NFR-5 | The program hangs: stop | within 0.35 s | `test_car` |
| NFR-6 | A person can always stop the car | one key, or one button on every screen | `test_car`, `test_dashboard` |
| NFR-7 | The phone page is closed or locked: stop | within a second or so | `test_dashboard` |
| NFR-8 | Simple to install | one `pip install`, four libraries | [README](../README.md) |
| NFR-9 | No number hidden in the code that must be tuned | all in `configs/`, marked measured, estimated or guess | review |

## 5. Rules

1. The driver sees only pictures. It never reads the true position from the simulator.
2. Speed never goes above `max_speed_pct`, or backward beyond `max_reverse_pct`, in `configs/real.yaml`.
3. After any stop for safety, only a person can start the car again. One exception can be turned on for the race:
   `resume_s` lets it go on alone when lost video returns within a few seconds.
4. Videos that show people's faces are not put in the repository.

## 6. Assumptions and risks

| Risk | What we do |
| --- | --- |
| The car turns too wide for the U-turns. On `pink_1` no line exists for a circle over about 27 cm, and our car needs 27.5 and 39 cm | choose the car that turns tighter; drive in the direction where most bends go to its better side; backing up as a last resort |
| Another car is faster, or turns more to one side | `tools.calibrate` measures it from a recording |
| The camera of another car looks a little higher or lower. Two degrees are enough to leave the road | `tools.camera_angle` measures it from a recording |
| Video freezes | UDP instead of TCP; drive on by memory for up to 1 s; `tools.video_check` |
| Pictures come late, all together | after a gap take the newest one, not the first; `tools.sim_race --late` tests it |
| Pictures arrive broken | recognize them by the borders between the blocks of the video; drive on by memory for up to 1 s |
| The same command is slower or faster, by the battery | the driver measures its speed while driving; `tools.sim_race --full-speed` tests it |
| The delay is longer than believed | `tools.car latency` measures it |
| The light in class is different | dark lines are compared with the floor next to them, not with a fixed gray |
| Another track in the demo | no map; tested on random sheets |
