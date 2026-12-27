# גיבוי נתונים – AB#210 (מיכל)
**סיפור:** 111 גיבוי נתונים ושרידות · **AC:** גיבוי יומי ב-03:00, RTO עד 4 שעות, RPO עד 24 שעות

## מה קיים
| קובץ | מה הוא עושה |
|---|---|
| `backend-core/app/services/backup_service.py` | "צילום" של כל השורות בטבלאות שב-`BACKUP_TABLES`. קורא כל טבלה בדפים של 1,000 שורות (לפי `id`), כי Supabase מחזיר עד 1,000 שורות לבקשה |
| `backend-core/app/data/backup_storage.py` | שמירת הצילום כקובץ JSON בתיקייה `BACKUP_DIR` (ברירת מחדל `backups/`, מחוץ ל-git) |
| `backend-core/app/services/backup_scheduler.py` | הרצה אוטומטית כל יום ב-`BACKUP_TIME` לפי `BACKUP_TIMEZONE` (03:00 שעון ישראל) |
| `backend-core/app/data/backup_offsite.py` | עותק של כל גיבוי ל-Storage פרטי בפרויקט Supabase נפרד לגיבויים (כשהוא מופעל) |
| `backend-core/app/backup_cli.py` | גיבוי ידני מהשורת פקודה של השרת (לבדיקות ולתרגיל השחזור, AB#216) |

### גיבוי ידני
```
docker compose exec backend-core python -m app.backup_cli
```
**אין כתובת HTTP לגיבוי ידני, בכוונה.** עד שתהיה בדיקת הרשאת מנהלת (AB#240, יעל), רק מי שיש לה גישה לשרת יכולה להפעיל גיבוי. אחרי AB#240 אפשר להחזיר כתובת `POST /backup/run` שבודקת: משתמשת מחוברת (טוקן תקין) + `role = 'admin'` + `status = 'active'` בטבלת `profiles`.

## הגדרות (`.env`, ראו `.env.example`)
| משתנה | ברירת מחדל | מתי להדליק |
|---|---|---|
| `BACKUP_SCHEDULE_ENABLED` | `false` | רק בשרת שבאמת צריך לגבות. לא בלפטופים |
| `BACKUP_TIME` / `BACKUP_TIMEZONE` | `03:00` / `Asia/Jerusalem` | |
| `BACKUP_DIR` | `backups/` | |
| `BACKUP_OFFSITE` | (ריק) | `supabase` רק בשרת שמגבה, אחרי שפרויקט הגיבויים מוכן |
| `BACKUP_SUPABASE_URL` / `BACKUP_SUPABASE_KEY` | | הכתובת ומפתח ה-anon של **פרויקט הגיבויים** (לא של האפליקציה) |
| `BACKUP_BUCKET` | `backups` | |
| `BACKUP_WRITER_EMAIL` / `BACKUP_WRITER_PASSWORD` | | המשתמשת backup-writer. **הסיסמה רק בסביבת השרת, לא ב-git ולא ב-.env.example** |

## מה נדרש כדי להרחיב את הגיבוי לכל הנתונים וליעד נפרד

### א. גישה לכל השורות (חוסם, עדי)
היום הגיבוי קורא דרך ה-API של Supabase עם מפתח anon, ולכן הוא רואה רק מה שה-RLS מרשה. ב-`profiles` (004) כל משתמשת רואה רק את השורה שלה, וב-`audit_log` אף תפקיד לא יכול לקרוא (כולל `service_role`, בכוונה).
**נדרש:** נתיב שרת מהימן לפעולות מנהל (התוכנית של עדי: חיבור שרת מוגבל). שתי אפשרויות:
1. **חיבור ישיר ל-PostgreSQL עם `pg_dump`** של סכמת `public` (ואם אפשר גם `auth.users`). מגבה הכל, כולל מבנה, בלי תלות ב-RLS. זו ההמלצה שלי לגיבוי מלא.
2. **משתמש DB ייעודי לגיבוי** עם הרשאת `select` בלבד על הטבלאות, שהקוד הקיים יתחבר דרכו.

### ב. טבלאות להוסיף ל-`BACKUP_TABLES`
| טבלה | מיגרציה | מה צריך לשים לב |
|---|---|---|
| `profiles` | 004 | חוסם א'. ה-`id` הוא uuid שמקושר ל-`auth.users`, אז שחזור דורש גם את משתמשי ה-Auth |
| `audit_log` | 202612160001 | חוסם א'. סגורה לכל התפקידים, אפשר לגבות רק בחיבור ישיר (אפשרות 1) |
| `login_attempts` | 005 | אין עמודת `id` (המפתח הוא `user_id`). ✅ הקוד מוכן: `ORDER_COLUMNS` ב-`backup_service.py` קורא אותה לפי `user_id`, והשחזור מדלג על מונה ה-id |
| `assignments` | 007 | ה-`id` הוא text ולא מספר רץ. ✅ הקוד מוכן: השחזור מקדם מונה רק כשיש מונה (נבדק על PostgreSQL 16) |
| `grades`, `tasks`, `notifications`, `notification_preferences`, `improvement_suggestions` | 002–004 | `id` מספרי, מתאים לקוד הקיים. לבדוק RLS של כל אחת (שייכות לצוותים אחרים) |
| טבלאות חדשות מ-PR-ים פתוחים (summaries, materials, submissions...) | | להוסיף אחרי שימוזגו |

### ג. קבצים (Storage)
חומרי קורס שמורים ב-Supabase Storage ולא בטבלאות (Storage של צוות 1). צריך גיבוי נפרד של ה-bucket-ים (הורדה של כל הקבצים או העתקה ליעד הגיבוי).
**קובצי CSV של הייבוא לא נשמרים בכלל** (נקראים בזיכרון, נבדקים ונזרקים; אישרה שירה, PR #43), ולכן אין מה לגבות מהם. מה שנשמר מהייבוא הוא המשתמשים ב-`profiles` ושינויים ב-`audit_log`.

### ד. יעד נפרד בענן ✅ הקוד מוכן
**ההחלטה (עדי, 23/12):** Storage פרטי בפרויקט Supabase **ייעודי לגיבויים**, נפרד מפרויקט האפליקציה ומפרויקט הטסט.

**איך זה עובד:** הגיבוי נשמר קודם כקובץ מקומי (כך שכישלון בהעלאה לא מאבד את הגיבוי), ואז אותו קובץ עולה ל-bucket הפרטי `backups` בפרויקט הגיבויים. אם ההעלאה נכשלת, הגיבוי הלילי נרשם כשגיאה בלוג.

**אבטחה, בלי service_role:** בפרויקט הגיבויים יש משתמשת אחת, backup-writer. ה-policy (`supabase/backup-project/001_backup_bucket.sql`) מרשה לה **רק להעלות** קבצים חדשים: היא לא יכולה לראות, לקרוא, לדרוס או למחוק גיבויים (`x-upsert: false`). גם אם הסיסמה שלה תדלוף, אי אפשר לגנוב או למחוק איתה גיבויים. קריאה וניקוי נעשים על ידי בעלת הפרויקט ב-Dashboard.

**הקמה (פעם אחת, על ידי בעלת פרויקט הגיבויים):**
1. לפתוח פרויקט Supabase חדש לגיבויים בלבד.
2. Authentication: לכבות הרשמה עצמית ("Allow new users to sign up").
3. Authentication → Users → Add user: ליצור את backup-writer עם סיסמה חזקה, ולהעתיק את ה-id שלה.
4. להדביק את ה-id ב-`supabase/backup-project/001_backup_bucket.sql` ולהריץ אותו ב-SQL Editor **של פרויקט הגיבויים בלבד**.
5. בשרת שמגבה: `BACKUP_OFFSITE=supabase` ושאר המשתנים מהטבלה למעלה ב-`.env`. **את הסיסמה לא שמים ב-`.env`**: מכניסים אותה בטרמינל שמפעיל את Docker, בדיוק כמו `LOGIN_DATABASE_URL`, ו-`docker-compose.yml` מעביר אותה ל-backend-core (`BACKUP_WRITER_PASSWORD=${BACKUP_WRITER_PASSWORD:-}`):
   - Linux/Mac: `read -r -s BACKUP_WRITER_PASSWORD && export BACKUP_WRITER_PASSWORD`
   - Windows PowerShell: `$s = Read-Host -AsSecureString; $env:BACKUP_WRITER_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))`
6. לבדוק: `docker compose exec backend-core python -m app.backup_cli`. אמורה להופיע השורה `off-site copy: supabase://backups/...`.

**מדיניות שמירה וניקוי** (הצעה, לאישור עדי):
- **שומרים 30 יום אחורה.** גיבוי יומי, ולכן בערך 30 קבצים בכל רגע נתון.
- **מי מנקה:** בעלת פרויקט הגיבויים (עדי), **פעם בחודש**, ב-Dashboard → Storage → `backups`: מוחקים קבצים שהתאריך בשם שלהם ישן מ-30 יום.
- **למה ידני:** ל-backup-writer אין הרשאת מחיקה, בכוונה, כדי שמי שמשיגה את הסיסמה שלה לא תוכל למחוק גיבויים. ניקוי אוטומטי היה מצריך הרשאת מחיקה שגרתית בשרת.
- **גודל:** כל גיבוי שוקל כמה עשרות KB. 30 קבצים רחוקים מאוד ממגבלת 1GB של התוכנית החינמית.
- **לפני מחיקה:** לוודא שהגיבוי של אתמול קיים ונפתח, כדי שלא מוחקים את כולם בטעות.

**נבדק:** 12 בדיקות pytest (`tests/test_backup_offsite.py`): כבוי כברירת מחדל, העלאה עם הטוקן של backup-writer ולא עם מפתח, אין דריסה, הקובץ המקומי נשאר כשההעלאה נכשלת, הסיסמה לא מופיעה בהודעות שגיאה, ושם ברור להגדרה חסרה. ה-policy נבדק על PostgreSQL 16 עם הדמיה של Storage: backup-writer מעלה, אבל לא רואה, לא משנה ולא מוחק. משתמשת אחרת ו-anon לא יכולות להעלות.

## שחזור
תרגיל השחזור (AB#216) ותוצאותיו: `docs/restore-drill.md`.
