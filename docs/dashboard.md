# Dashboard

One web page that connects, drives, tests and shows everything: the simulator, the real car, and the saved races. Do the
[setup](simulator.md) first. Commands start with `python`.

![The page on a computer and on a phone, with the simulated car](media/dashboard.jpg)

| Command | What it does |
| --- | --- |
| `-m tools.dashboard --fake` | Practice. It can never connect to the real car |
| `-m tools.dashboard` | Simulated or real car. The page works only on this computer |
| `-m tools.dashboard --phone` | Also from a phone on the same Wi-Fi |

The page opens by itself in the browser. Its address changes on every start, so an address from before does not work any more. With
`--phone`, the button "פתיחה בטלפון" at the top of the page shows a code: scan it with the phone's
camera, and the page opens there. For the real car, join the car's Wi-Fi first and close the phone app.
The page itself needs no internet. Leave the terminal open: closing it, or Ctrl+C in it, stops the car and closes the site.

## Driving

1. Choose the car, who drives, and the highest speed. It starts at 40%, the speed of our recorded races. For the simulated car,
   choose a board too. Then press "התחברות" in the bar at the bottom.
2. Check that the picture moves and the road is marked. Press "סע" (go).
3. "עצור" (stop) or SPACE stops the car, from any page that is open.

| Who drives | What it does |
| --- | --- |
| מירוץ | `RaceDriver`: segments the road and plans the speed ahead |
| נתיב | `LaneDriver`: follows the center dashes |
| ידני | You: hold "גז" to move, and left/right to steer. Arrows and WASD work too |

While it drives, the dial shows the speed command, with a pink mark at the highest speed you allowed, and the steering wheel
turns with the wheel command. The clock runs from "סע". With the simulated car, laps are counted by the distance it drove. With
the real car nobody knows that, so press "סיום הקפה" each time it passes the line.

"בדיקות" runs the same tests as `tools.car` (check, motor, latency). They only show a suggested
value. You write it into the config file yourself.

## The simulator on the page

With the simulated car, the page shows the camera and also the **whole board from above**, with the car on it. The blue line is where
the car drove. The driver never gets this picture: it knows only what the camera sees. With the real car there is no such
picture, because nobody knows where the car is.

Boards: our white one, and the two pink ones (`tracks/`). This car turns in 20 cm, tighter than ours. For a car
that turns like ours, use `tools.sim_race --our-car`.

## Saved drives

"המירוצים שלנו" are the recorded races of this repository ([docs/races](races)). Below them are the drives saved on this computer. "צפייה" plays the
video in the page, with its true times: every picture is shown when it was really taken, by `commands.csv`. The page refuses to play
while the car drives, because the car needs the computer.

## What stops the car

- STOP. The zero is sent from the request itself, it does not wait for the driving loop.
- Letting go in manual mode. If the "let go" message is lost, it counts as released after 0.5 s.
- The page that pressed "סע" is silent for 1 s: closed, phone locked, or no Wi-Fi.
- No new picture for 1 s (before that it goes on by memory, slower), a crash of the driver, Disconnect, or Ctrl+C.

After each of these only "סע" starts it again. Connecting again never does.
If the computer itself loses the car's Wi-Fi, no stop can arrive. See [real-car.md](real-car.md).

## What was tried

On 27 December, with the simulated car:

- **Screens:** 18 sizes in Chromium, before and during a drive: phones from 320 pixels wide, upright and sideways, tablets, small laptops, and
  screens up to 2560 pixels. Nothing scrolls sideways, no text is cut, and "עצור" is always on the screen. On a phone held sideways
  the bars are thin, and the board is beside the camera.
- **The engine of Safari** (WebKit): a phone upright and sideways, a tablet and a computer. The live pictures, the letters and a drive work.
- **Use:** connect, "סע", driving a lap, "עצור", SPACE, and the recording in the list, on the white board and on `pink_1`. Driving by hand
  with two fingers. A question of a test, and "עצור" while it waits. Watching a race, pausing it and moving its slider. Scanning the code from
  a picture of the screen, driving from the page that it opens, and stopping that drive from the computer.
- No errors in the page. Without a car it said that there is no video after 16 s.

**With the real car and a real phone it was not tried yet.**

## Phone: read before relying on it

- **To practice with the simulated car**, put the computer and the phone on the same network. School networks often do not let devices
  reach each other. Then turn on the hotspot of an Android phone and join it with the computer and with the other devices.
- The first time, Windows may ask whether to let Python use the network. Allow it, for public networks too.
- One device drives. The others see the drive, and can stop it.
- With the real car, the phone needs the car's Wi-Fi to accept a **second device. This was never tested.** If the phone
  cannot join, or the video stops when it does, drive from the computer.
- **Turn off the automatic lock of the phone.** A dark screen counts as a closed page, so the car stops. The page cannot keep the
  screen on by itself: browsers allow that only for secure addresses (https).
- **Another way to try, without the car's Wi-Fi:** connect the phone to the computer with a USB cable and turn on USB
  tethering (sharing the internet) on the phone. The computer stays on the car's Wi-Fi. Then start
  `-m tools.dashboard --phone`, and open the address that is not marked "on the car's Wi-Fi". Not tested yet.
- Windows Firewall may ask for permission the first time. Allow Python on public networks too:
  Windows usually treats the car's Wi-Fi as public. Without that the phone sees nothing.
- The phone may warn that this Wi-Fi has no internet. Stay connected to it.
- The address contains a secret that changes on every start. Whoever has it can drive the car.
  The connection is not encrypted.
- Keep the screen on. A locked phone stops the car.

## Good to know

- The colours are electric blue, white and pink, like our pink boards. In the bar at the bottom, the one solid pink button is the one to
  press now: connect, then go, then stop. During a drive the races are hidden, so nothing else on the page asks to be pressed.
- The small drawings have lines of speed behind them, because this is a race. The letters are
  [Rubik](https://github.com/googlefonts/rubik), a free font (SIL Open Font License, in `src/web/static/fonts/OFL.txt`). They are files of this
  project, because the car's Wi-Fi has no internet.
- Videos are `mp4v`. Most browsers do not play that, so the program opens the file and sends the page single pictures.
  A video that you download opens in a video player.
- One recording is saved for each drive, from "סע" to stop, in `runs/<time>/`.
- Only one connection at a time. Do not run `tools.car` next to the dashboard.

## How it works

`src/car/session.py` still does the driving, unchanged. `WebWindow` takes the place of the desktop
window and gives the loop its keys (G, SPACE, Q). `SafeLink` sits between the loop and the car and
lets speed through only while `DrivePermit` is valid. `VideoFeed` makes JPEGs in its own thread from
the newest picture only, so a slow phone cannot delay driving. `Board` draws the simulated board, in the same thread. `Player` opens
a saved video and gives the picture of the moment that the page asks for.
