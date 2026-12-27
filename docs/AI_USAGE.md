# Use of AI

We used Claude Code (Anthropic) as a programming assistant.

| Part | What the AI did | What we did |
| --- | --- | --- |
| Road finder, race driver, recovery | wrote code and tests | decided the approach: borders first, dashes as proof; found on the real car what was wrong, and recorded it |
| Phone page, tools | wrote code and tests | asked for one page that runs everything |
| Tuning | ran simulations, read our recordings, compared | chose the goals, tried each version on the car |
| Documents | wrote them from the measurements | supplied the facts about the car and the track |
| Track and car | nothing | drew the tracks, measured the car, drove it |

Rules we gave it: write tests first, never write a result that was not measured, never let the driver read
the simulator's true position, and never weaken the safety stops. Commits written with it say so.
