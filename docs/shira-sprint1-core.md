# ספרינט 1 – משימות שירה (אפיק 32) | 20/12/2026
סיפורים: 69 קליטה המונית (205, 212) · 73 איפוס סיסמה (217, 219) · 82 חסימת משתמש (209, 215)

## מה נבנה
| משימה | קבצים | endpoint / מסך |
|---|---|---|
| 205 תצוגה מקדימה | `services/user_import.py` (`build_preview`), `UserImportPreview.jsx` | `POST /api/core/admin/users/import/preview` · כפתור "ייבוא משתמשים" (מנהלת) |
| 212 ייבוא ודוח | `user_import.run_import`, `data/user_provisioning.py`, `data/admin_store.py` | `POST /api/core/admin/users/import` · אישור ← דוח + הורדת CSV |
| 217 קישור איפוס | `services/password_reset.py`, `data/password_reset_repository.py`, `ForgotPassword.jsx` | `POST /api/core/auth/password-reset` · "שכחתי סיסמה" במסך ההתחברות |
| 219 מסך איפוס | `ResetPassword.jsx`, `passwordReset.js` | `POST /api/core/auth/password-reset/complete` · נפתח מהקישור במייל (גם לקישור הראשון של משתמש מיובא) |
| 209 חסימה בדשבורד | `services/user_admin.py`, `UserBlocking.jsx` | `GET /api/core/admin/users?q=` · `PUT /api/core/admin/users/{id}/status` |
| 215 אכיפה | `api/account_guard.py` (`active_identity`, `admin_identity`) | בדיקת status עדכני בכל בקשה מוגנת; חסימה מנתקת את ה-sessions |

## כללים שמומשו
- הייבוא משתמש ב-`normalize_national_id`, `find_duplicates` ו-`build_report` של מיכל (208/214). שגיאה גוברת על כפילות.
- רק מנהלת פעילה ניגשת למסכי המנהלת. התפקיד והסטטוס נקראים מ-profiles עם הטוקן שלה, בכל בקשה.
- אי אפשר לחסום את עצמך או מנהלת אחרת. כל שינוי status נרשם ב-audit log של מיכל עם מזהה המנהלת (request.jwt.claims).
- איפוס סיסמה: תשובה זהה גם למייל לא רשום; אותה מדיניות סיסמה כמו בהרשמה של עדי; הקישור של Supabase חד-פעמי ופג תוקף; הטוקן נמחק מכתובת הדפדפן מיד.
- ההתחברות של עדי כבר דוחה חשבון חסום. 215 מוסיף: מי שנחסמה כשהיא מחוברת מאבדת גישה בבקשה הבאה (403 + `X-Account-Status: blocked`), והמסך מנתק אותה.

## הגדרה כדי שזה יעבוד מול Supabase
1. Supabase → Authentication → URL Configuration → Redirect URLs: להוסיף `http://localhost:3000/` (או `AUTH_REDIRECT_URL`).
2. פעולות מנהלת (תצוגה מקדימה מול המסד, חסימה): צריך את `LOGIN_DATABASE_URL` של עדי מיוצא בטרמינל שמריץ את backend-core.
3. ייבוא בפועל (212): אין צורך במפתח נוסף. היצירה בקישור חד-פעמי עם המפתח הציבורי (`/auth/v1/otp`), בלי service_role – לפי כלל הצוות (עודכן 20/12 בערב, אחרי הערת מיכל ב-PR #43).
4. שליחת מיילים: ה-SMTP המובנה של Supabase מוגבל לכמה מיילים בשעה. לייבוא אמיתי צריך SMTP מותאם ב-Supabase Auth (אפשר לתאם עם מיכל יעיש, #167).
5. משתמש אדמין לבדיקה: לשנות ידנית ב-SQL Editor `update public.profiles set role='admin' where email='...'`.

## פתוח / לתאם
- **AC של 73 – תוקף 15 דקות:** ב-Supabase → Authentication → Email (Email OTP Expiration) לקבוע 900 שניות. ברירת המחדל היא שעה.
- **AC של 82 – הודעה בהתחברות עתידית "חשבונך נחסם, פנה למזכירות":** בבקשות מוגנות ההודעה כבר מוצגת (215). ההתחברות של עדי מחזירה למשתמשת חסומה את ההודעה הכללית "שם משתמש או סיסמה שגויים". הצעה: להציג את הודעת החסימה רק אחרי שהסיסמה נכונה, כדי לא לחשוף מי חסומה. לתאם עם עדי, כי זה הקוד שלה (auth_repository.py).
- עדי: הוספתי `dependencies=[Depends(active_identity)]` לנתיבי הפרופיל ב-`main.py` ו-`tests/conftest.py` (ברירת מחדל: סטודנטית פעילה בבדיקות).
- יעל (240, RBAC): להחליף את `require_admin` בבדיקת התפקידים המשותפת כשתמוזג.
- שירותים אחרים (courses, ai, analytics) עדיין לא בודקים status. להציע להם את אותה בדיקה.
- בדיקה ידנית מול Supabase אמיתי עוד לא בוצעה.

## בדיקות
- backend-core: 201 בדיקות עוברות (`pytest`), כולל הרצה על קובצי ה-fixtures: 7 נקלטות / 2 מדלגות / 5 נדחות.
- frontend: 82 בדיקות עוברות (`npm test`), `vite build` עובר.

## פרומפט + בקרה (לתיעוד ב-Wiki)
- פרומפט: "לסיים את משימות ספרינט 1 של שירה (205, 212, 217, 219, 209, 215) לפי CSV-contract.md, auth-contract.md והקוד שב-main; להשתמש במודולים של מיכל ולא לשכפל."
- בקרה: מיזוג main ופתרון קונפליקטים ידני; בדיקת התאמה לקובץ expected_results המשותף; בדיקות הרשאה (סטודנטית/מרצה/מנהלת חסומה = 403); וידוא שאין סיסמה בתשובות 422; אין מפתחות ב-Git.
