<div dir="rtl">

# תמלול שיחות

אתר פרטי לתמלול הקלטות של שיחות בעברית, עם הפרדה בין הדוברים.

## הקמה

האתר עולה ל-[Modal](https://modal.com) אוטומטית אחרי כל שינוי. צריך להגדיר שלושה סודות במאגר, תחת Settings ← Secrets and variables ← Actions:

| שם | ערך |
|---|---|
| `MODAL_TOKEN_ID` | מתוך Modal ‏(Settings ← API Tokens), מתחיל ב-`ak-` |
| `MODAL_TOKEN_SECRET` | מאותו מקום, מתחיל ב-`as-` |
| `APP_PASSWORD` | סיסמת הכניסה לאתר, 8 תווים לפחות |

הכתובת מופיעה בסוף הריצה של Deploy, בלשונית Actions.

## פרטיות

- השיחות וההקלטות נשמרות בדפדפן של הטלפון בלבד. ניקוי נתוני הדפדפן מוחק אותן.
- ההקלטה עולה ל-Modal לצורך התמלול ונמחקת כשהוא מסתיים. התמלול נמחק מהשרת אחרי שהגיע לטלפון. מה שנשאר מעבודה שנקטעה נמחק בתוך יומיים.
- המאגר הזה ציבורי: אין להעלות אליו הקלטות או תמלולים.

## דיוק

אין תמלול אוטומטי מושלם. בשיחה חשובה צריך להאזין ולבדוק, גם מילים שלא סומנו.

## מבנה

- `engine.py`: תמלול וזיהוי דוברים ([ivrit.ai](https://huggingface.co/ivrit-ai/whisper-large-v3-ct2), [pyannote](https://github.com/pyannote/pyannote-audio))
- `server.py`: השרת. `modal_app.py`: האירוח. `site/`: האתר
- בדיקות: `python3 -m unittest discover tests`

</div>
