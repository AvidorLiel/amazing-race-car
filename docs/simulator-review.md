# Short review: which simulator?

We need a small car seen through a camera 3 cm above the floor, on a sheet that we draw. The driver
must run the same way on it and on the car. It has to install easily on a student's laptop.

| Simulator | What it is | Good for us | Problem for us |
| --- | --- | --- | --- |
| [Donkey Car](https://docs.donkeycar.com/guide/deep_learning/simulator/) | Unity simulator with a Python (Gym) wrapper, for small camera cars | Closest in spirit: small car, camera, lane | A new track or camera means changing the Unity project |
| [Gym-Duckietown](https://www.github.com/duckietown/gym-duckietown) | Python and OpenGL, began as a lane-following simulator | Fish-eye lens, random light and textures | Its own robot and road tiles, not a car that steers like ours or our sheet |
| [F1TENTH](https://github.com/f1tenth/f1tenth_simulator) | 2D race simulator, steering like a bicycle | Same motion model as ours, made for racing | Built around a laser scanner, not a camera |
| [CARLA](https://carla-ue5.readthedocs.io/en/latest/start_quickstart/) | Full-size city traffic on the Unreal engine | Very realistic | The current version asks for a graphics card with 16 GB and 130 GB of disk |
| **Our own** | Python, NumPy and OpenCV, in `src/sim` | Exactly our sheet, car and camera; no extra install | We must write it, and prove that it is close to reality |

**Choice: our own.** The world is flat: one sheet of paper. So a picture from the car is just a
perspective view of a drawing, which OpenCV makes with one function. No 3D engine is needed.

What we took from the others: the bicycle model (F1TENTH), and random tracks, noise and blur (Duckietown).

## How close is it to the real car?

| Part | Real | Simulator |
| --- | --- | --- |
| Track | `pink_1`, 70 x 100 cm | the same shape, measured from a photo; also our white board `white_1`, our pink board `pink_2`, and random sheets |
| Camera | 1280 x 720, 18 pictures a second in our drives | the same; height, angle and zoom [measured from our recordings](real-car.md) |
| Size, axles | 6.8 x 3.2 cm, 4.0 cm | the same |
| Top speed | 47 to 83 cm/s, by mode | 47 cm/s, set higher to copy our car |
| A lap of the white board at 40% | 10.0 to 12.7 s, 11.2 on average | 11.1 s, or 11.5 s with late pictures |
| When pictures arrive | every 47 ms, but the Wi-Fi holds some up and then delivers them together | on time, or late as in our recorded race with `--late` |
| Turning circle | 27.5 cm right, 37 to 42 cm left, from recordings of our car | 20 cm for an ideal car, or the real numbers with `--our-car` |
| Delay | 0.21 s, from recordings of our car | 0.12 s, or 0.21 s with `--our-car` |
| Acceleration | not measured yet | **guessed** |

**What real videos taught us.** Our road finder was nearly perfect in the simulator, but on real videos
it found the road in only 63% to 80% of the pictures, and sometimes on the wrong side of a border. Real cars
drive off the middle, so often only one border is in view, and real dashes are short and thick. After fixing
that, it is 88% to 100%. A simulator is good for testing driving, but does not replace real pictures.
