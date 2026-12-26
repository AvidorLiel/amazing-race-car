# Use of AI

We used Claude Code (Anthropic) as a programming assistant.

| Part | What the AI did | What we did |
| --- | --- | --- |
| Road finder, race driver, recovery | wrote code and tests | decided the approach: borders first, dashes as proof; reported how the real car behaved |
| Phone page, tools | wrote code and tests | chose what it should do, tried it |
| Tuning | ran simulations and compared | chose the goals |
| Documents | wrote them from the measurements | supplied the facts about the car and the track |
| Track and car | nothing | drew the tracks, measured the car, drove it |

Rules we gave it: write tests first, never write a result that was not measured, never let the driver read
the simulator's true position, and never weaken the safety stops. Commits written with it say so.
