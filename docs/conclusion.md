# Conclusion

**What we built.** A program that drives a mini RC car by its camera: it finds the road, plans a line and a
speed, steers, and corrects itself when it leaves the road. With it come a simulator, a page for the phone,
recording of every race, and tests.

**What works.** In the simulator the ideal car drives 6.1 laps a minute at 80% speed without leaving the lane, in both
directions. The goal was 5, and the pass mark is 1. In five real videos of the course, the road is found
in 90% to 99% of the pictures.

**On our own car.** In a [recorded race](races/real-car-1) on our white board, at 40% speed, it drove 5 laps in the
first minute and 9 in a row, with nobody touching the controls. The best lap took 10.0 s, and the pass mark is 60 s. It stopped
by itself a few times and went on. After the ninth lap it turned too much at the end of a bend, crossed the border
and followed the road next to it. In three more drives of the same night it drove [5](races/real-car-2) and
[12 laps](races/real-car-3) in a row on the white board and [8](races/real-car-4) on the pink one. They were slower for two reasons. It
often stopped and backed up for no reason, 18% to 34% of the time (8% in the first race). And in two of them the same command moved
the car at only 20 and 18 cm/s, not 34, probably because of the battery.

We found out why it stopped (point 2) and fixed it. With the fixed version we drove our best race, in class: [race 6](races/real-car-6). It drove
for almost 5 minutes and about 24 laps, 5 of them in the first minute, and never backed up. After 11 laps we turned it around by hand, and it drove
12 more in the other direction.

A race of the same afternoon was less good: [6 laps](races/real-car-5) in a row.
In the first two it left the lane and came back alone, and the last four took 54 seconds, with one stop. It swung from
side to side all the time. We measured the car in a video from above: its wheels turn more than our settings said, so every
correction was too strong. We wrote a version with smaller corrections, but it never drove on the real car. So the project holds
the version that did, and the newer one waits on the [side branch](https://github.com/AvidorLiel/amazing-race-car/tree/later-changes).

**What we learned**

1. **Simple image processing was enough.** The track has clear rules (two borders, dashes between them), and
   writing the rules down took less than collecting pictures for a model. It is also easier to explain.
2. **The simulator can fool you.** Our road finder was almost perfect in it, but in five real
   videos it missed the road in 20% to 37% of the pictures. Later it happened again. The camera angle was a guess, 2
   degrees wrong, and the simulator drew its pictures with the same guess. So all tests passed, while the real car
   stopped and backed up in the middle of the road. Real pictures have to be part of the tests.
3. **The car matters as much as the code.** A car that turns in a 31 cm circle cannot pass the tight U-turns
   of `pink_1`, however good the program is.
4. **Delay is the enemy of speed.** The car acts on old pictures. Knowing the delay is worth more than a stronger
   motor. And a delay that changes is worse than a long one: after a gap in the video the first picture is an old one, and a
   program that takes it for new believes that it left the road.
5. **A recording is a measurement.** From the videos of our own drives we measured the camera angle, the turning circle
   to each side and the delay. All three guesses had been wrong. We should have recorded and looked earlier.

**What we would do next.** Drive the version with the smaller corrections many times on both boards and count how often it succeeds, let the
car measure its own turning circle while it drives, and check the lens with a chessboard.
