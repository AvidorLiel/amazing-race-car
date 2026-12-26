# Conclusion

**What we built.** A program that drives a mini RC car by its camera: it finds the road, plans a line and a
speed, steers, and corrects itself when it leaves the road. With it come a simulator, a page for the phone,
recording of every race, and tests.

**What works.** In the simulator the car drives 6.1 laps a minute at 80% speed without leaving the lane, in both
directions. The goal was 5, and the pass mark is 1. In five real videos of the course, the road is found
in 88% to 100% of the pictures.

**On our own car.** *To be written after the races, from the table in [testing.md](testing.md#races-on-the-real-car).*
So far, video, motor and steering work, and it drove by camera for a while before it left the road.

**What we learned**

1. **Simple image processing was enough.** The track has clear rules (two borders, dashes between them), and
   writing the rules down took less than collecting pictures for a model. It is also easier to explain.
2. **The simulator can fool you.** Our road finder was almost perfect in it, but in five real
   videos it missed the road in 20% to 37% of the pictures. Real pictures have to be part of the tests.
3. **The car matters as much as the code.** A car that turns in a 31 cm circle cannot pass the U-turns
   of this track, however good the program is.
4. **Delay is the enemy of speed.** The car acts on old pictures. Knowing the delay is worth more than a stronger
   motor.

**What we would do next.** Measure the car that races, use its numbers in the simulator, calibrate the lens with
a chessboard, and add pictures from our own races to the tests.
