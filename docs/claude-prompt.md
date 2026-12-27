# פרומפט להמשך העבודה ב-VS Code

את ממשיכה פרויקט קיים. קראי את כל הקובץ, אחר כך את `docs/handoff.md`, `docs/real-car.md`, `docs/control-loop.md`,
`docs/testing.md` ו-`docs/demo.md`, ורק אז התחילי מ"מה לעשות עכשיו". הקובץ נכון ל-27.12.2026 בבוקר, אחרי תיקון זווית המצלמה.

## 1. עם מי את עובדת ואיך
- **ליאל** (פנייה בלשון נקבה) ו**רון**, עבודה בזוג. עונים **בעברית**, גם אם היא כותבת באנגלית.
- מנחים **צעד קצר אחד בכל פעם**, במילים פשוטות, עם פקודה מלאה להעתקה והסבר קצר מה היא עושה. עונים קצר.
- Windows, Python 3.11. מריצים `python ...` ישירות, בלי `.venv`. התיקייה: `amazing-race-car` בשולחן העבודה
  (יש רווח בנתיב, אז שמים אותו במירכאות).
- המאגר: https://github.com/AvidorLiel/amazing-race-car, ציבורי, ענף `main`. לכן לא מעלים אליו פנים של אנשים או פרטים אישיים. ליאל אישרה לדחוף ישירות ל-`main`, בלי pull request.
  לא דוחפים ל-`someone121/boaz-car`, שהוא המאגר הישן.
- שניהם צריכים להיות מסוגלים להסביר את הקוד למרצה.
- **לוח זמנים:** ההגשה הסופית עד יום שלישי, 29.12.2026. הקישור למאגר כבר הוגש ב-27.12. ההדגמה בכיתה נקבעה במקור ל-27.12 ב-17:00.
  שואלים את ליאל אם גם היא זזה. שעתיים לפני ההדגמה מפסיקים לשנות קוד, רק מתאמנים ומטעינים.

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
| הקפה אחת ברכב האמיתי, פחות מ-60 שניות, בתוך הנתיב | `docs/races/real-car-1` | **הושג:** 5 הקפות בדקה הראשונה, 9 ברצף. 12 ברצף בנסיעה 3. על הוורוד `pink_2` (נסיעה 4) 8 ברצף, 13.5 עד 36.4 שניות להקפה |
| README עם הבעיה וההיקף | `README.md` | מוכן |
| SRS | `docs/SRS.md` | מוכן |
| סקירת סימולטורים | `docs/simulator-review.md` | מוכן |
| סימולטור קרוב למציאות | `src/sim`, `docs/simulator.md` | מוכן |
| לולאת בקרה | `docs/control-loop.md` | מוכן |
| סימון על וידאו אמיתי: אמצע בצהוב, Wheel, Speed | `python -m tools.overlay video.mp4` | מוכן |
| כיוונון ו-benchmark, סימולטור ווידאו אמיתי | `docs/benchmark/race.md` | מוכן |
| אסטרטגיית בדיקות | `docs/testing.md` | מוכן |
| מירוצים מוקלטים: מקור, סימון, CSV | סימולטור: `docs/races/simulation`, ועם הרכב שלנו `docs/races/simulation-our-car`. רכב: `docs/races/real-car-1` עד `real-car-5`, `runs/` | חמש נסיעות מתועדות, עם CSV וסרטון של הרצפה בלבד. בנסיעה 5 יש גם הסרטון המקורי. **חסר:** הסרטון המקורי של נסיעות 1 עד 4 (`raw.mp4`), בלי פנים של אנשים. הסרטונים המלאים צריכים לעלות לכונן |
| אפליקציה לטלפון | `python -m tools.dashboard --phone`, `docs/dashboard.md` | מוכן. נבדק בדפדפן עם רכב מדומה, לא בטלפון ורכב אמיתיים |
| הדגמה מצולמת בכיתה | `docs/demo.md` | **חסר** |
| סיכום | `docs/conclusion.md` | מוכן, לעדכן אחרי עוד נסיעות |

עוד לפני ההגשה: לשאול מתי ההדגמה ועל איזה מסלול, לקרוא את `docs/AI_USAGE.md` ולוודא שהוא נכון,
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
**הרכב:** WLtoys/XKS 6401, 6.8 על 3.2 ס"מ, 29.3 גרם, 4.0 ס"מ בין הצירים. המצלמה 3.5 ס"מ לפני הציר האחורי.
מהירות מרבית 47 עד 83 סמ"ש, לפי המצב. כ-15 דקות נסיעה על 30 דקות טעינה.

**חיבור:** Wi-Fi בשם `WL_FPV_CAR_...`. וידאו: `rtsp://172.16.11.1/live/ch00_1` ב-UDP (יצא הכי טוב במדידה). פקודות: UDP אל
`172.16.11.1:23458`. ב-Wi-Fi של הרכב אין אינטרנט, ולכן **גם את לא זמינה אז**. נותנים לה את כל הצעדים לפני שהיא עוברת.
אפשר לנסות אינטרנט מהטלפון בכבל USB במקביל ל-Wi-Fi של הרכב. זה לא נוסה.

**מסלולים:** הצורה יכולה להשתנות. שני גבולות שחורים, ו**תמיד מקווקו ביניהם** (הכלל של ליאל: קודם גבולות, המקווקו לא אחיד).
- `pink_1`: 70 על 100 ס"מ, הקפה 310 ס"מ, נתיב 12 ס"מ, שתי פניות פרסה צרות.
- `pink_2`, הלוח הוורוד שלנו: 70 על 100 ס"מ, הקפה 250 ס"מ, שלוש פינות ישרות.
- `white_1`, הלוח הלבן: 160 על 60 ס"מ, הקפה 328 ס"מ. **הכביש 12 ס"מ בישר ועד כ-20 בפניות**, ומקווקווים עד 6–7 ס"מ.
- על הלוחות יש קווי עיפרון בהירים. הקוד מסנן אותם בסף כפול. הרגישות: `min_ink` ב-`configs/driver.yaml`.

**מצלמה, קוטר סיבוב והשהיה, נמדדו מההקלטות של 27.12** (איך: `docs/real-car.md`):
- המצלמה מסתכלת 3.5 מעלות **למעלה**, בגובה 3.18 ס"מ, מוקד 632 פיקסלים (`configs/sim.yaml`). קודם היה ניחוש שגוי.
- **לרכב אחר יכולה להיות זווית אחרת:** בחמשת סרטוני הקורס היא 0.3 עד 0.6 מעלות למטה. טעות של מעלה לא מזיקה, שתיים כן.
  `python -m tools.camera_angle` מודד אותה מהנסיעה האחרונה ואומר מה לרשום.
- עיגול של 27.5 ס"מ ימינה ו-37 עד 45 שמאלה (`car` ב-`configs/real.yaml`). לכן **נוסעים עם כיוון השעון**. רכב שמסתובב חד יותר שמאלה
  נוסע בכיוון ההפוך. נוסחה: `זווית = atan(8 / קוטר)`.
- השהיה 0.18 עד 0.21 שניות, מהמצלמה עד הגלגלים.
- את `pink_1`, עם פניות הפרסה הצרות, אי אפשר לעבור בנסיעה קדימה מעל כ-27 ס"מ. הרכב הזה יחזור שם אחורה.

**מנוע:** 128 עצירה. על הרצפה הוא זז רק מ-142–148, ולכן 1% כבר שולח 144. אם הרכב עומד, התוכנה מוסיפה כוח לבד.

**מהירות ב-`--speed 40`:** 34, 32, 20 ו-18 סמ"ש בארבע נסיעות מוקלטות, כנראה לפי הסוללה. לכן הרכב מודד את המהירות שלו תוך כדי נסיעה.

**וידאו:** המצלמה מצלמת כל 47 מילישניות, אבל ה-Wi-Fi מעכב תמונות ואז מוסר כמה מהן ביחד, מהישנה לחדשה.

## 6. מה כבר עשינו
1. סימולטור, זיהוי כביש, נהג מירוץ (`--race`) שמתכנן מהירות, האטה לפני פניות, למידת המסלול בהקפה הראשונה.
2. וידאו שנקטע: ממשיכים מהזיכרון, מאטים אחרי 0.3 שניות, עוצרים אחרי שנייה.
3. חזרה אחורה כשיוצאים מהכביש, עד 3 פעמים (`src/control/recovery.py`).
4. וידאו עם חוט פענוח אחד: פחות השהיה. הגה מלא. יותר כוח למנוע. מקשים שעובדים גם בעברית. סינון עיפרון.
5. **הלוח הלבן (27.12, לילה):** בסרטון מהטלפון הרכב נסע יפה בישר, נעצר בפנייה באמצע הנתיב, נסע אחורה ונפל מהלוח. שחזרנו את הלוח
   הלבן בסימולטור (`tracks/white_1.yaml`) ומצאנו: הקוד הניח רוחב קבוע וחשב מקווקו ארוך לגבול. עכשיו הולכים לפי המקווקו
   כשהכביש מתרחב, ולפני נסיעה אחורה עוצרים ומסתכלים שוב.
6. **זווית המצלמה (27.12, בוקר):** בסרטונים של ליאל הרכב עצר וחזר אחורה באמצע הכביש. זווית המצלמה הייתה ניחוש שגוי,
   ולכן הכביש נראה צר וקרוב יותר, המקווקו נפסל בפניות והרכב חשב שהוא בחוץ. מדדנו אותה מההקלטות. עכשיו קו שנגמר באמצע התמונה
   הוא מקווקו וקו שנמשך עד הקצה הוא גבול, המקווקו שיש לידו גבול הוא אמצע הכביש, ומה שהמצלמה רואה גובר על הזיכרון.
7. **תמונות באיחור ומהירות שמשתנה (27.12, בוקר):** אחרי הפסקה בווידאו התמונה הראשונה ישנה, והרכב חשב שהוא יצא
   מהכביש. עכשיו לוקחים את החדשה ביותר (`src/car/camera_stream.py`). מד המהירות (`src/perception/speedometer.py`) משווה את כל
   הקווים בין שתי תמונות, ולא רק מקווקווים. הסימולטור יודע לחקות את שני הדברים: `--late` ו-`--full-speed` ב-`tools.sim_race`.
8. **תמונות שבורות (27.12, בוקר):** בסרטון קצר ה-Wi-Fi איבד חלקים מהתמונות, והרכב פנה לפי כביש שלא קיים ונפל מהלוח.
   `src/car/broken_picture.py` מזהה תמונה כזו לפי קפיצות בהירות בגבולות הריבועים של הווידאו, והרכב ממשיך מהזיכרון. בסימולטור: `--broken`.
9. **חזרה אחורה (27.12, בוקר):** הרכב חוזר אחורה ב-4 עד 16 סמ"ש, בערך 9, והתוכנה חשבה 30. לכן היא חשבה שהוא
   כבר חזר לכביש, עצרה שוב באותו מקום וויתרה (`lost`). עכשיו `src/perception/speedometer.py` מודד את המרחק מהתמונות גם אחורה, ואחרי
   ניסיון הרכב רשאי להיות עדיין קצת מעבר לקו, כל עוד זה לא מחמיר (`src/control/recovery.py`).

10. **אור על הלוח וחזרה ארוכה מדי (27.12, צהריים):** ברק מהמנורות נראה כמו קצה הלוח והסתיר את הכביש. עכשיו הוא לא מפריע
    (`src/perception/ink.py`). הרכב חוזר אחורה פחות, וממשיך קדימה אם הדרך קדימה מחזירה אותו לכביש. עם זה הוא נסע בכיתה.
11. **זיגזג (27.12, ערב):** הגלגלים פונים יותר ממה שהיה בהגדרות, וכל תיקון היה חזק מדי. סטייה קטנה מקבלת תיקון קטן
    (`src/control/race_driver.py`), וההגדרות נמדדו בסרטון מלמעלה. לכל רכב: `python -m tools.calibrate`.
12. **רכב שעומד ליד הכביש שלו (27.12, ערב):** מבחוץ הגבול נראה כמו גבול של נתיב שכן, אז הוא התעלם מהכביש שלו ונתקע. עכשיו הוא זוכר איפה
    הכביש היה וחוזר אליו (`beside` ב-`src/perception/road.py`).
13. **מד המהירות (27.12, ערב):** בכיתה הוא טעה עד 30%. עכשיו הוא מסתכל רק על הקווים של הכביש שלו, ומשווה תמונות במרחק 0.12 עד 0.3 שנייה.

**תוצאות:** סימולטור ותמונות אמיתיות: `docs/benchmark/race.md`. הרכב האמיתי: 9 הקפות ברצף עם `6ee9598`, הגרסה שלפני כל התיקונים האלה.
בכיתה ב-27.12 ב-17:00, עם `e427b46` (עד 10): 6 הקפות ברצף, 4 מהן ב-54 שניות, אבל עם זיגזג. **11 עד 13 עוד לא נוסו על הרכב.** עוד שלוש נסיעות מוקלטות מאותו לילה, גם הן לפני התיקונים: 5 ו-12
הקפות ברצף על הלבן, 8 על הוורוד.

## 7. מה לעשות עכשיו, לפי הסדר
1. `git status` ו-`git pull`. אם יש שינויים מקומיים בהגדרות: `git stash`, אחר כך `git pull`. לא מריצים `git stash pop`, כי הוא מערבב
   הגדרות ישנות.
2. נסיעה עם הגרסה החדשה על הלבן, ואז על הוורוד, עם כיוון השעון: `python -m tools.car drive --race --speed 40`. לפני **G**: הכביש ירוק
   והצהוב על המקווקו. בוורוד, אם הוא יוצא בפניות: `--speed 30`.
3. אם היא פחות טובה מהקודמת: `git checkout -q e427b46`, הגרסה מהכיתה. חזרה: `git switch main`.
4. **לפתוח את התיקייה האחרונה ב-`runs/`** ולאבחן לפי הנתונים, לא לפי ניחוש. שם: `raw.mp4`, `overlay.mp4`, `commands.csv`,
   `telemetry.csv` והעתק של ההגדרות. לחפש את השנייה שלפני היציאה או העצירה:

   | מה רואים | מה זה אומר |
   | --- | --- |
   | `wheel` ב-0 או 100 | ההגה עד הסוף. לנסוע לאט יותר, או לבדוק את כיוון הנסיעה |
   | הרכב מזגזג, או שמחליפים רכב | נסיעה של חצי דקה, ואז `python -m tools.calibrate` |
   | רכב אחר, והוא עוצר באמצע הכביש או מפספס פניות | זווית המצלמה: `python -m tools.camera_angle` |
   | הצהוב לא על המקווקו | טעות זיהוי. שומרים את התמונה כבדיקה ב-`tests/golden` (רצפה בלבד) ומתקנים ב-`src/perception/road.py` |
   | הצהוב במקום וההגה מאחר | השהיה: `command_latency_s` ב-`configs/real.yaml`, או `turn_early_s` ב-`configs/race.yaml` |
   | תמונות חסרות, או `broken` ב-`mode` | וידאו נקטע או נשבר: מתקרבים לרכב, ו-`python -m tools.video_check` |
   | `speed` גדול מ-0 והרכב עומד | סוללה או מנוע |

5. שורה לכל נסיעה בטבלה ב-`docs/testing.md`, רק במה שנמדד. את הזמנים לוקחים מה-CSV, כי הסרטונים מתנגנים מהר מדי.
6. דשבורד עם הרכב ועם טלפון אמיתי, לפי `docs/dashboard.md`.
7. שעתיים לפני ההדגמה מפסיקים לשנות קוד. חזרה על `docs/demo.md`, טעינה, והדגמה מצולמת. אחריה: לעדכן את `docs/conclusion.md`.

## 8. פקודות ותקלות
```bash
python -m tools.drive --race --speed 80
python -m tools.sim_race --our-car --track pink_2 --speed 40 --late 1 --full-speed 95
python -m tools.car drive --race --speed 40
python -m tools.dashboard --phone
python -m tools.video_check
python -m tools.camera_angle
python -m pytest
```
- מקשים: **G** סע, **רווח** עצור, **Q** צא ושמור. קודם לוחצים על חלון הווידאו. יוצאים תמיד עם Q, אחרת ההקלטה עלולה להיפגם.
- רק תוכנה אחת מחוברת לרכב. תוכנה שנשארה פתוחה שולחת לו "עצור". סוגרים את החלון שלה, וגם את אפליקציית הטלפון.
- אין וידאו: לבדוק שה-Wi-Fi עדיין של הרכב, ושרכב אחר כבוי. Windows חוזר לפעמים לרשת אחרת.
- `lost`: איבד את הכביש. רווח, להחזיר לאמצע הנתיב, G.

**התחילי מסעיף 7, צעד 1. בדקי בעצמך את מה שאפשר, ואז תני לליאל צעד אחד קצר.**
