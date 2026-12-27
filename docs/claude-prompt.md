# פרומפט להמשך העבודה ב-VS Code

את ממשיכה פרויקט קיים. קראי את כל הקובץ, אחר כך את `docs/handoff.md`, `docs/real-car.md`, `docs/control-loop.md`,
`docs/testing.md` ו-`docs/demo.md`, ורק אז התחילי מ"מה לעשות עכשיו". מצב הקוד כאן נכון ל-commit `1b69d6b`, 27.12.2026 בלילה.

## 1. עם מי את עובדת ואיך
- **ליאל** (פנייה בלשון נקבה) והשותף **רון**. עונים **בעברית**, גם אם היא כותבת באנגלית.
- מנחים **צעד קצר אחד בכל פעם**, במילים פשוטות, עם פקודה מלאה להעתקה והסבר קצר מה היא עושה. הודעות ארוכות מבלבלות אותה.
- Windows, Python 3.11. מריצים `python ...` ישירות, בלי `.venv`. התיקייה: `C:\Users\Alex Avidor\Desktop\amazing-race-car`
  (יש רווח בנתיב, אז שמים אותו במירכאות).
- המאגר: https://github.com/AvidorLiel/amazing-race-car, פרטי, ענף `main`. ליאל אישרה לדחוף ישירות ל-`main`, בלי pull request.
  לא דוחפים ל-`someone121/boaz-car`, שהוא המאגר הישן.
- שניהם צריכים להיות מסוגלים להסביר את הקוד למרצה.
- **לוח זמנים:** הגשה והדגמה חיה ביום ראשון 27.12.2026 בשעה 17:00. אחרי 15:00 לא משנים קוד, רק מתאמנים ומטעינים.

## 2. המטלה הרשמית, מילה במילה (I2SE_Exe4)

> **Ex4: The Amazing Race: Real-time Autonomous Control of RC cars**
>
> **Goal:** Design an end-to-end system for an autonomous driving framework for a mini RC car.
>
> **Note:** This assignment should be addressed as a "need-to-work" challenge: make sure your solution fully addresses the
> requirements and can actually be demonstrated in a live demo.
>
> **Problem statement:** Given a video feed from an FPV RC car, design a real-time control loop allowing the RC car to perform
> as many racing loops as possible in 1 minute (without getting out of the lane).
>
> **Guidelines:**
> 1. The actual track may change, yet the minimal requirement in order to pass is to perform a full (single) loop on the given
>    track in under 1 minute, without getting off the track (stay in the lane).
> 2. Each group will get an RC mini car for testing, yet in order to get such a car you need to demonstrate the following two
>    preliminary requirements:
>    - Given a [video](https://drive.google.com/drive/folders/1jj92klRiupMEFItmWtfEUqrbJhAcGD6k) (FPV from the car), compute in
>      real time the middle line and mark it (say in yellow) and mark the required controls in terms of wheel and speed (see
>      image example - 55% wheel is a bit right of forward).
>    - Find (or construct) a related simulation for an FPV car simulation: demonstrate your control solution on the simulation,
>      and make sure the simulation is as close as possible to the physical video (fpv car).
> 3. The actual racing will be held in TA sessions and in class; your goal is to maximize the number of laps without getting off
>    the track in 1 minute.
> 4. The RC car control should be done without any "human in the loop" - your computer should be doing all the controlling
>    autonomously; here is a [starting point](https://github.com/naomital/my-car-control/tree/master).
> 5. Your repository should be applicable for the common student (not just CS) → KISS and fun.
>
> **Requirements:**
> 1. It should work in this class, represented in a real demo.
> 2. KISS - the students should have a simple smartphone app (web-based application).
>
> **To Do:**
> 1. Create a repository, define the problem and the scope of the project (all in the README).
> 2. Define an SRS document (Software Requirements Spec).
> 3. Perform a short technical review on related simulations.
> 4. Find or construct your optimal simulation (should be as close as possible to the real video and control nature of the RC
>    mini car).
> 5. Given a simulation video, design a control loop framework for driving the car in the simulation.
> 6. Given a video from the RC car, add an overlay showing the lane center and your required controls: Wheel and Speed (no
>    reverse needed).
> 7. Define the training mechanism & benchmark for the car, both in simulation and on real videos.
> 8. Define a testing strategy.
> 9. Perform a set of races; make sure to record everything: Original video, Overlay Video, CSV file with <time, frame, wheel,
>    and speed> commands at the original video frame rate.
> 10. Perform a well-recorded demo in class.
> 11. Conclude the assignment; write down a short description of the framework results.
>
> **Q & A:** Are there additional FPV videos? Sure, see this
> [folder](https://drive.google.com/drive/folders/1zMIV-rVv_wuREcIlwvaJFOS4YzLVBvpX?usp=sharing).

## 3. מה מוכן ומה חסר, לפי המטלה

| דרישה | איפה | מצב |
| --- | --- | --- |
| הקפה אחת ברכב האמיתי, פחות מ-60 שניות, בתוך הנתיב | `docs/races/real-car-1` | **הושג:** 5 הקפות בדקה הראשונה, 9 ברצף |
| README עם הבעיה וההיקף | `README.md` | מוכן |
| SRS | `docs/SRS.md` | מוכן |
| סקירת סימולטורים | `docs/simulator-review.md` | מוכן |
| סימולטור קרוב למציאות | `src/sim`, `docs/simulator.md` | מוכן |
| לולאת בקרה | `docs/control-loop.md` | מוכן, לעדכן בזיהוי כביש שמתרחב |
| סימון על וידאו אמיתי: אמצע בצהוב, Wheel, Speed | `python -m tools.overlay video.mp4` | מוכן |
| כיוונון ו-benchmark, סימולטור ווידאו אמיתי | `docs/benchmark/race.md` | מוכן, המספרים מלפני התיקון האחרון |
| אסטרטגיית בדיקות | `docs/testing.md` | מוכן |
| מירוצים מוקלטים: מקור, סימון, CSV | סימולטור: `docs/races/simulation`. רכב: `runs/` | נסיעה אחת מתועדת. חסרות עוד 2–3, ושורה בטבלה ב-`docs/testing.md` לכל אחת |
| אפליקציה לטלפון | `python -m tools.dashboard --phone`, `docs/dashboard.md` | מוכן, לא נוסה בטלפון ורכב אמיתיים |
| הדגמה מצולמת בכיתה | `docs/demo.md` | **חסר** |
| סיכום | `docs/conclusion.md` | מוכן, לעדכן אחרי עוד נסיעות |

עוד לפני ההגשה: לתת למרצה ולרון גישה למאגר הפרטי, לשאול על איזה מסלול ההדגמה, לקרוא את `docs/AI_USAGE.md` ולוודא שהוא נכון,
ולהעלות את הסרטונים הטובים לכונן משותף (`runs/` לא בגיט).

## 4. כללים לקוד
- פשוט: עיבוד תמונה רגיל, NumPy, OpenCV, PyYAML והספרייה הסטנדרטית. **בלי ספריות חדשות.**
- קודם בדיקה שנכשלת, אחר כך תיקון (TDD). הבדיקות: `python -m pytest`, כמה דקות. commits קטנים, עם הסבר על כל אחד.
- הנהג לעולם לא קורא את המיקום האמיתי מהסימולטור.
- לא מחלישים את עצירות הבטיחות ב-`src/car`.
- לא כותבים תוצאה שלא נמדדה. מה שנבדק רק בסימולטור, אומרים את זה.
- לא מעלים לגיט סרטונים או תמונות עם אנשים.
- מכשולים (SketchDrive) הם פרויקט אחר. לא עובדים עליהם עכשיו.
- לא מפעילים את הרכב לבד. ליאל מריצה כל פקודה שמזיזה אותו, כשהיא לידו ואצבע על רווח.

## 5. העובדות
**הרכב:** WLtoys/XKS 6401, 6.8 על 3.2 ס"מ, 29.3 גרם, 4.0 ס"מ בין הצירים. המצלמה בגובה 3.1 ס"מ, 3.5 ס"מ לפני הציר האחורי.
מהירות מרבית 47 עד 83 סמ"ש, לפי המצב. כ-15 דקות נסיעה על 30 דקות טעינה.

**חיבור:** Wi-Fi בשם `WL_FPV_CAR_...`. וידאו: `rtsp://172.16.11.1/live/ch00_1` ב-UDP (יצא הכי טוב במדידה). פקודות: UDP אל
`172.16.11.1:23458`. ב-Wi-Fi של הרכב אין אינטרנט, ולכן **גם את לא זמינה אז**. נותנים לה את כל הצעדים לפני שהיא עוברת.
אפשר לנסות אינטרנט מהטלפון בכבל USB במקביל ל-Wi-Fi של הרכב. זה לא נוסה.

**מסלולים:** הצורה יכולה להשתנות. שני גבולות שחורים, ו**תמיד מקווקו ביניהם** (הכלל של ליאל: קודם גבולות, המקווקו לא אחיד).
- `pink_1`: 70 על 100 ס"מ, הקפה 310 ס"מ, נתיב 12 ס"מ, שתי פניות פרסה צרות.
- `white_1`, הלוח הלבן: 160 על 60 ס"מ, הקפה 328 ס"מ. **הכביש 12 ס"מ בישר ועד כ-20 בפניות**, ומקווקווים עד 6–7 ס"מ.
- על הלוחות יש קווי עיפרון בהירים. הקוד מסנן אותם בסף כפול. הרגישות: `min_ink` ב-`configs/driver.yaml`.

**קוטר סיבוב, הסיכון הגדול:** ברכב 1 נמדדו 31 ס"מ שמאלה ו-44.5 ימינה, אבל כשההגה הגיע רק לחצי מהטווח (64/192).
עכשיו שולחים 32/224, ו**לא מדדו שוב**. צוותים אחרים מדדו 20–26 באותו דגם. את `pink_1` אי אפשר לעבור בנסיעה קדימה מעל כ-27 ס"מ.
נוסחה: `זווית = atan(8 / קוטר)`.

**מנוע:** 128 עצירה. על הרצפה הוא זז רק מ-142–148, ולכן 1% כבר שולח 144. אם הרכב עומד, התוכנה מוסיפה כוח לבד.

**מהירות:** בסרטון מהטלפון נמדדו כ-34 סמ"ש בישר, כנראה ב-`--speed 40`. **השהיה:** 0.23 שניות, נמדד משתי נסיעות מוקלטות (27.12).

## 6. מה כבר עשינו
1. סימולטור, זיהוי כביש, נהג מירוץ (`--race`) שמתכנן מהירות, האטה לפני פניות, למידת המסלול בהקפה הראשונה.
2. וידאו שנקטע: ממשיכים מהזיכרון, מאטים אחרי 0.3 שניות, עוצרים אחרי שנייה.
3. חזרה אחורה כשיוצאים מהכביש, עד 3 פעמים (`src/control/recovery.py`).
4. וידאו עם חוט פענוח אחד: פחות השהיה. הגה מלא. יותר כוח למנוע. מקשים שעובדים גם בעברית. סינון עיפרון.
5. **התיקון האחרון (27.12):** בסרטון מהטלפון הרכב נסע יפה בישר, נעצר בפנייה באמצע הנתיב, נסע אחורה ונפל מהלוח. שחזרנו את הלוח
   הלבן בסימולטור (`tracks/white_1.yaml`) ומצאנו: הקוד הניח רוחב קבוע וחשב מקווקו ארוך לגבול. עכשיו הולכים לפי המקווקו
   כשהכביש מתרחב, ולפני נסיעה אחורה עוצרים ומסתכלים שוב.
6. **התנדנדות (27.12):** ברכב ההגה קפץ מצד לצד בישר, עד שיצא. בסימולטור זה קורה כשהרכב מסתובב חד יותר ממה שרשום. לכן ב-`configs/real.yaml`
   רשום עכשיו עיגול 21 ס"מ (20.9 מעלות) במקום 26. **זו הנחה שצריך לבדוק:** למדוד את קוטר הסיבוב, או לחשב אותו מההקלטות. אם הרכב
   האמיתי מסתובב ב-26, הערך הזה גרוע יותר. ניסינו גם לכוון רחוק יותר קדימה בישר: זה פגע ב-`pink_1`, ובוטל.

**תוצאות בסימולטור:**
- `pink_1`, עיגול 20 ס"מ, 80%: 6.1 הקפות בדקה בלי יציאות. נמדד לפני התיקון האחרון.
- לוח לבן, 40%, 25 שניות, רכב מהיר כמו בסרטון, בכיוון שבסרטון: עיגול 23 ס"מ: 2.17 הקפות, 0 יציאות. 26: 1.83 ויציאה אחת.
  31/44: 1.04 ו-4 יציאות. בכיוון ההפוך, עיגול 23: 2.15 ויציאה אחת.

**ברכב האמיתי:** הוא נסע לבד ב-55 לזמן מה עם נהג ישן, ויצא מהכביש. עם `00d3fc0` הוא עשה 9 הקפות ברצף (`docs/races/real-car-1`). לפני כן: אחרי התיקון האחרון ליאל דיווחה
"עדיין יוצא או נעצר". לא ידוע אם היא הריצה את `1b69d6b`, ולא ראינו הקלטה של הנסיעה.

## 7. מה לעשות עכשיו, לפי הסדר
**עדכון 27.12, לילה:** הרכב עשה 9 הקפות ברצף ב-`--speed 40` על הלוח הלבן, עם ההגדרות של `00d3fc0`. לא משנים קוד או הגדרות בלי
סיבה מדודה. נשאר: עוד נסיעות מוקלטות, דשבורד מהטלפון, הדגמה מצולמת. הצעדים 2–6 רק אם הוא חוזר לצאת.

1. `git status` ו-`git log --oneline -1`. צריך להיות `1b69d6b` או חדש ממנו. אם לא: `git stash`, אחר כך `git pull`. לא מריצים
   `git stash pop`, כי הוא מערבב הגדרות ישנות.
2. **לפתוח את התיקייה האחרונה ב-`runs/`** ולאבחן לפי הנתונים, לא לפי ניחוש. שם: `raw.mp4`, `overlay.mp4`, `commands.csv`,
   `telemetry.csv` והעתק של ההגדרות. לחפש את השנייה שלפני היציאה או העצירה:

   | מה רואים | מה זה אומר |
   | --- | --- |
   | `wheel` ב-0 או 100 | ההגה עד הסוף. צריך רכב שמסתובב חד יותר, או להיכנס לפנייה לאט ורחב יותר |
   | הצהוב לא על המקווקו | טעות זיהוי. שומרים את התמונה כבדיקה ב-`tests/golden` (רצפה בלבד) ומתקנים ב-`src/perception/road.py` |
   | הצהוב במקום וההגה מאחר | השהיה: `command_latency_s` ב-`configs/real.yaml`, או `turn_early_s` ב-`configs/race.yaml` |
   | תמונות חסרות | וידאו נקטע: `python -m tools.video_check` |
   | `speed` גדול מ-0 והרכב עומד | סוללה או מנוע |

3. להריץ את הזיהוי על `raw.mp4` האמיתי (`python -m tools.overlay`), ולתקן עד שהצהוב יושב על המקווקו בכל הפניות.
4. למדוד קוטר סיבוב בכל רכב עם ההגה המלא: `python -m tools.car drive`, מקש A עד `wheel 0`, ואז W. אחר כך D עד `wheel 100`. לבחור את הרכב
   שמסתובב חד יותר ולרשום זוויות ב-`car` שב-`configs/real.yaml`.
5. `python -m tools.car check` (גלגלים באוויר), ו-`python -m tools.car latency --speed 30`.
6. `python -m tools.car drive --race --speed 40`. לפני **G**: כביש ירוק וצהוב על המקווקו. מעלים ב-10 רק אחרי הקפה נקייה.
   **להשיג קודם הקפה אחת מוקלטת. רק אחר כך מהירות.**
7. למלא את הטבלה ב-`docs/testing.md`, ואת `docs/conclusion.md`, README ו-SRS, רק במה שנמדד.
8. לעדכן את `docs/benchmark/race.md` עם הגרסה האחרונה, גם על חמשת הסרטונים. בדגימה קטנה (290 תמונות) הכביש נמצא ב-87–100%.
9. דשבורד עם טלפון אמיתי, חזרה על `docs/demo.md`, הטענת שני הרכבים.

## 8. פקודות ותקלות
```bash
python -m tools.drive --race --speed 80
python -m tools.sim_race --track white_1 --speed 40 --circle 23
python -m tools.car drive --race --speed 40
python -m tools.dashboard --phone
python -m tools.video_check
python -m pytest
```
- מקשים: **G** סע, **רווח** עצור, **Q** צא ושמור. קודם לוחצים על חלון הווידאו. יוצאים תמיד עם Q, אחרת ההקלטה עלולה להיפגם.
- רק תוכנה אחת מחוברת לרכב. תוכנה שנשארה פתוחה שולחת לו "עצור". סוגרים את החלון שלה, וגם את אפליקציית הטלפון.
- אין וידאו: לבדוק שה-Wi-Fi עדיין של הרכב, ושרכב אחר כבוי. Windows חוזר לפעמים לרשת אחרת.
- `lost`: איבד את הכביש. רווח, להחזיר לאמצע הנתיב, G.

**התחילי מסעיף 7, צעד 1. בדקי בעצמך את מה שאפשר, ואז תני לליאל צעד אחד קצר.**
