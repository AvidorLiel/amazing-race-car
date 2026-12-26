"""Hebrew for the questions and answers of the tools in tools/car.py."""
from __future__ import annotations

import re

REAL = "configs/real.yaml"
# (pattern of the English text, Hebrew). {0}, {1} are the groups of the pattern.
TEXTS = (
    (r"Hold the car with all wheels in the air", "הרימו את המכונית כך שכל הגלגלים באוויר."),
    (r"Did the front wheels turn LEFT", "הגלגלים הקדמיים פנו שמאלה?"),
    (r"Did the front wheels turn RIGHT", "הגלגלים הקדמיים פנו ימינה?"),
    (r"Are the front wheels straight", "הגלגלים הקדמיים ישרים?"),
    (r"Rear wheels: ", "לאן הסתובבו הגלגלים האחוריים?"),
    (r"Did the wheels spin and then stop by themselves",
     "הגלגלים הסתובבו ואז נעצרו לבד אחרי בערך שנייה?"),
    (r"Swap steer_left_byte", "ההיגוי הפוך. החליפו בין steer_left_byte ל-steer_right_byte "
                              f"בקובץ {REAL}."),
    (r"Change steer_center_byte", f"שנו את steer_center_byte ב-2 עד 4 בקובץ {REAL} ובדקו שוב."),
    (r"Set motor_start_byte to 112 and full_speed_byte to 96",
     f"המנוע הפוך. כתבו motor_start_byte: 112 ו-full_speed_byte: 96 בקובץ {REAL}."),
    (r"The motor did not move", "המנוע לא זז. הטעינו את המכונית והפעילו את בדיקת המנוע."),
    (r"The car does not stop when it loses Wi-Fi",
     "המכונית לא נעצרת כשהקשר נותק. סעו לאט ועמדו קרוב אליה."),
    (r"Stopping on lost Wi-Fi was not checked",
     "העצירה בניתוק לא נבדקה: קודם צריך שהמנוע יעבוד."),
    (r"this computer is not on the car's Wi-Fi",
     "אין וידאו: המחשב לא מחובר ל-Wi-Fi של המכונית (WL_FPV_CAR). אם פועל VPN, כבו אותו."),
    (r"but the camera does not answer",
     "אין וידאו: המחשב ב-Wi-Fi של המכונית, אבל המצלמה לא עונה. כבו והדליקו את המכונית, "
     "חכו 20 שניות ונסו שוב. אם זה חוזר, הטעינו אותה."),
    (r"the camera answers but sends no picture",
     "אין וידאו: המצלמה עונה אבל לא שולחת תמונה. כנראה הטלפון עדיין משתמש בה: סגרו את האפליקציה, "
     "כבו את ה-Wi-Fi בטלפון, כבו והדליקו את המכונית ונסו שוב."),
    (r"Cannot send commands: (.*)", "אי אפשר לשלוח פקודות למכונית: {0}"),
    (r"The connection was lost during the '(.*)' step",
     "הקשר נותק בשלב '{0}', ולכן הוא והשלבים שאחריו לא נבדקו. "
     "הטעינו את המכונית, ודאו שהמחשב עדיין ב-Wi-Fi שלה ובדקו שוב."),
    (r"The picture froze for (\d+) s during the '(.*)' step",
     "התמונה קפאה ל-{0} שניות בשלב '{1}'."),
    (r"The connection was lost at power (\d+)",
     "הקשר נותק בעוצמה {0}. אם זה חוזר גם עם סוללה מלאה וקרוב למכונית, "
     "המנוע מושך יותר מדי חשמל."),
    (r"The motor works, forward, from power (\d+)",
     "המנוע עובד, קדימה, מעוצמה {0}. לא צריך לשנות כלום."),
    (r"The motor starts only at (\d+)\. Set (motor_start_byte: \d+) and (full_speed_byte: \d+)",
     f"המנוע מתחיל לזוז רק בעוצמה {{0}}. כתבו {{1}} ו-{{2}} בקובץ {REAL}."),
    (r"The motor runs backward at (\d+)\. Set (motor_start_byte: \d+) and (full_speed_byte: \d+)",
     f"המנוע הסתובב אחורה בעוצמה {{0}}. כתבו {{1}} ו-{{2}} בקובץ {REAL}."),
    (r"The motor never moved", "המנוע לא זז, אבל הקשר החזיק. "
                               "בדקו שהמכונית נוסעת עם האפליקציה שלה בטלפון."),
    (r"The picture hardly moved", "התמונה כמעט לא זזה. שימו את המכונית על המסלול או "
                                  "הגבירו את המהירות."),
    (r"Delays \(ms\): (.*)", "השהיות (אלפיות שנייה): {0}"),
    (r"Set (command_latency_s: [\d.]+)", f"ערך מוצע: כתבו {{0}} בקובץ {REAL}."),
    (r"Everything works", "הכול עובד."),
)
YES_NO = (("y", "כן"), ("n", "לא"))
DIRECTIONS = (("f", "קדימה"), ("b", "אחורה"), ("n", "לא הסתובבו"))
READY = (("", "מוכן"),)


def translate(text: str) -> str:
    """Hebrew for a known text, otherwise the text itself."""
    for pattern, hebrew in TEXTS:
        if match := re.search(pattern, text):
            return hebrew.format(*match.groups())
    return text


def buttons(question: str) -> list[dict[str, str]]:
    answers = READY
    if "[y/n]" in question:
        answers = YES_NO
    elif "[f]orward" in question:
        answers = DIRECTIONS
    return [{"answer": answer, "text": text} for answer, text in answers]
