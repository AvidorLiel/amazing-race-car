# The control loop

Runs once for each picture: 25 times a second in the simulator, and 18 in our recorded race. The simulator, the real car and the phone page all use
the same driver. It gets a picture and a time, and gives back wheel % and speed %.

| Step | Question | File |
| --- | --- | --- |
| 1 | What does the floor look like from above? | `src/perception/bev.py` |
| 2 | Where is the road? | `src/perception/road.py` |
| 3 | Is that our road, or the lane next to it? | `src/control/race_driver.py`, `_believable` |
| 4 | Which line should the car drive? | `src/control/race_driver.py`, `find_line` |
| 5 | How fast? | `src/planning/speed_profile.py` |
| 6 | How much to turn the wheel? | `src/control/pure_pursuit.py` |
| 7 | Did we leave the road? | `src/control/recovery.py` |
| 8 | Send it | `src/car/link.py` |

**1. From above.** We know how high the camera is and where it looks, so each floor pixel has a place in cm.
Only the part from 10 to 33 cm ahead of the rear wheels is used. Nearer than that the camera sees nothing, and
farther away thin lines are not clear. The camera angle must be right: with a guess that was 2 degrees off,
everything looked a quarter nearer than it is ([how we measured it](real-car.md)).
The small map in the corner of the driving window and of `overlay.mp4` shows this view, with the car and how its wheels are turned
(`src/perception/from_above.py`).

**2. The road.** First, what is a line? Pencil is lighter than marker, and also thinner. So a pixel is a line for
sure only if it is dark and there is enough ink in the 7 mm around it (`min_ink` in `configs/driver.yaml`). A
lighter pixel counts only right next to a sure one: it is the soft edge of the same line. These two thresholds
are called hysteresis (`src/perception/ink.py`).

The board shines, so a window in front of the car makes a bright stripe on it. The program took such a stripe for
the edge of the board and threw the road away: in one drive of 27 December this happened at the same bend in every
lap, the car stopped there four times and at last backed off the board. Now everything brighter than the board is
first cut down to its brightness. On the same recording the road is then found in 926 of 930 pictures, before it
was 820.

What is the board? The lines are drawn on it, so its color is the usual one a little beside the lines. At the edge of the
board most of the picture is the floor of the room, and a program that took the usual color of the whole picture for the
board followed the border on the wrong side, off the board.

Is a line a border or a dash? Look where it ends. A border goes all around the board, so in the picture it ends only
where the view ends. A dash ends in the middle of the picture. The length says little: on our white board some
dashes are 7 cm long, and a border with a hole in it has short pieces.

Between two borders there is always a dashed line, so the dashes lead: if a row of them starts at the car and has a
border beside it, the middle of the road is that row. This also works where the road is 9 cm wide or 20, as in the
bends of our boards. After the row, or without one, the path walks on through the places that are half a lane from a
border. It may not cross a border.

A border looks the same from both sides. A car that stood outside, beside the road, took the strip on its own side of the
line for the road, and drove farther away. So a road without dashes is not believed when a row of dashes lies just behind its
border. Then the car is outside, and the road is where the dashes are. If that is near the road that the car
remembers, it is the road it left, and it drives back to it. If it is a whole lane away, it is the lane next to ours, and is ignored.

Every road comes with a trust from 0 to 1. Below 0.5 the car does not steer by it, and goes on by memory.

**3. Memory.** The car remembers the road it saw a moment ago, and moves it as the car moves. A road that
suddenly appears more than 3 cm away is the neighbor lane, and is ignored. If only the start of the road is
in a new place, that start is ignored too, unless it stays there for three pictures.

**Learning the track** (`src/planning/lap_memory.py`). In the first lap the car writes down how much the road bends
at each centimeter. When the last stretch bends like one from a full turn (360 degrees) earlier, a lap was closed. From
then on, the road after the end of the picture is what was there one lap ago. It is matched again with every
picture, and forgotten if it stops fitting.

**Its own speed** (`src/perception/speedometer.py`). The same command drives the car almost twice as fast on one drive as
on another, probably because of the battery. The lines on the sheet do not move, so they tell the speed: the lines of
this picture, moved by what the car drove, must lie on the lines of a picture from 0.12 to 0.3 s ago. The program tries every
possible distance and keeps the one that fits best. When only straight borders are in view, every distance fits, and then it
asks the next picture. This corrects `max_speed_cm_s`, so a car that is faster than its settings still brakes in time.
Only lines near our own road count: chairs and people behind the board look as if they lie on the floor, and move in
another way. And it does not compare two pictures that came right after each other: the program knows when a picture came and
not when it was taken, so the car would seem to be very fast.

**Calibration** (`tools/calibrate.py`). The same idea after the drive, with more time: how far did the car drive and turn between
every two pictures? Then we give the commands of that drive to a simulated car, and look for the speed and the steering angles with
which it drives the same way. On a drive that was also filmed from above it found 67 cm/s at 100% (the film: 65), 17.6 degrees to
the left (18.3), 18.9 to the right (21.3) and 2.6 degrees to the right at 50% (3.0).

**Late pictures.** The Wi-Fi holds pictures up, and then delivers them all together, the oldest first. The program knows only
when a picture came, not when it was taken. So the first one after a gap shows the car where it was 0.1 s ago, and a driver
that takes it for a new one believes that it left the road. After a gap of over 0.1 s the program waits 0.02 s more and
takes the newest picture (`src/car/camera_stream.py`). And the driver follows its own motion in steps of 0.01 s, so that
each command counts from its own moment, also when no picture came for a while.

**Broken pictures.** When the Wi-Fi loses a part of a picture, the decoder fills the hole with blocks of 16 x 16 pixels
from older pictures. A driver that believes such a picture sees a road that is not there. So we look at the borders between
these blocks: if the brightness jumps on them much more often than three pixels beside them, the picture is broken
(`src/car/broken_picture.py`). The car then drives on by memory, as when a picture is late. After one second with only broken
pictures it stands and waits for a good one.

**4. The line.** A car cannot turn as sharply as it likes. So from where it is, we try nine wheel positions,
then nine more from each of those, and so on, and keep the best 300 each time. A line is bad if a corner of the
car crosses a border. This is why it swings out before a tight bend, like a bus. It is also a little bad to turn more
or less than the road itself turns. So a small mistake gets a small correction, and only a car that is about to leave the
lane turns hard (`gentle` in `configs/race.yaml`).

**5. Speed.** Each point ahead gets a limit: the sharper the bend, the slower. Then we go backward from
the far end and lower the speeds, so that there is time to brake. The end of what we see counts as a stop, so the
car never drives faster than it can see.

**6. The wheel (pure pursuit).** Pick the point of the line 6.5 cm away, and turn the wheels to the circle that
passes through it: `angle = atan(2 * wheelbase * sin(a) / distance)`, where `a` is the direction to the point.
Commands take time to arrive, so we aim from where the car *will be*, not from where the picture was taken.
If the wheels turn more than the settings say, every correction is too strong: the car is on the other side before it
can stop, and corrects back. That is [the zigzag of 27 December](benchmark/race.md#the-zigzag-of-27-december). The gentle
line of step 4 is there for the same reason.

**7. Recovery.** A little over the border, but the way ahead leads back onto the road within 10 cm: just drive on, slowly.
Off the road with no such way, or blind for 0.12 s: stop and look again. If the car stands on the road, or now sees a way back, drive on.
If not, back up 4 to 8 cm while turning the nose along the road, and drive on slowly. Backing up is the last resort: there is no camera
at the back, and the road runs 2 to 4 cm from the edge of the board. Our car fell off it backwards three times on 27 December, once after
it cut a corner by 2 cm with the road right in front of it. Our car backs up at 4 to 16 cm/s with the same
command, so the distance is measured from the pictures and not guessed. After that a wheel may still be a little over the border while
the car turns back. That is a new mistake only if it gets worse. After 3 tries in a row it stands still.
Where the car is on the road is known mostly from memory, because the camera does not see the floor beside the car. If
the picture and the memory disagree, the picture wins.

**8. Safety.** The link sends every command several times and limits the speed. When a picture is
late the car goes on by memory, and slows down after 0.3 s. No picture for 1 s, or a program that hangs for 0.3 s,
means stop.
