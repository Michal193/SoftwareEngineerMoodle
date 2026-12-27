# בדיקת עומס התחברות — AB#211 ו־AB#282

נבדק ב־27.12.2026 ב־Docker Desktop, מול PostgreSQL 17 עם TLS ו־1,000 חשבונות סינתטיים. שירות Core השתמש במסלולי ההתחברות ובכללי נעילת החשבונות הרגילים. ספק Auth מדומה רץ ברשת Docker פנימית. לכל מדידה הוקם מסד חדש. מחולל העומס פתח 1,000 בקשות יחד ומדד מתחילת הבקשה ועד קריאת התגובה המלאה.

| גרסה | Workers | ממוצע | p95 | p99 | מקסימום | הצלחה | Timeout |
|---|---:|---:|---:|---:|---:|---:|---:|
| בסיס `main` ב־`201631e` | 1 | 4.1895 שנ׳ | 4.2625 שנ׳ | 4.2659 שנ׳ | 4.2682 שנ׳ | 1,000/1,000 | 0 |
| מיחזור חיבורי HTTP ו־PostgreSQL | 1 | 2.3152 שנ׳ | 2.4642 שנ׳ | 2.4783 שנ׳ | 2.4854 שנ׳ | 1,000/1,000 | 0 |
| מיחזור חיבורים והגדלה ל־3 workers, הרצה 1 | 3 | 1.1715 שנ׳ | 1.5878 שנ׳ | 1.6101 שנ׳ | 1.6216 שנ׳ | 1,000/1,000 | 0 |
| מיחזור חיבורים והגדלה ל־3 workers, הרצה 2 | 3 | 1.0804 שנ׳ | 1.5017 שנ׳ | 1.5203 שנ׳ | 1.5292 שנ׳ | 1,000/1,000 | 0 |
| תיקיית העבודה, אימות נוסף עם `--strict` | 3 | 1.2374 שנ׳ | 1.7223 שנ׳ | 1.7299 שנ׳ | 1.7418 שנ׳ | 1,000/1,000 | 0 |

מיחזור החיבורים צמצם פתיחת חיבורי PostgreSQL עם TLS והקמת HTTP clients בכל התחברות. עם שלושה workers תגובות העומס ירדו מתחת ל־2 שניות בשתי החזרות. בגרסת Core המשולבת בעותק `main` עברו 294 בדיקות pytest. כיסוי הקוד ב־`login_store.py` היה 98% וב־`password_provider.py` היה 81%.

תוצאות אלה מודדות את Core עם ספק מדומה. ל־QA אמיתי נדרשת בדיקה תפקודית קצרה לפני הפצה. הגדרת שלושה workers נבחנה ב־Docker המבודד. בהפצה צריך לבדוק שמכסת החיבורים מאפשרת עד 16 חיבורי PostgreSQL לכל worker של Core, נוסף לחיבורים של שאר השירותים.

## הרצה מקומית חוזרת

מתוך תיקיית המאגר, כאשר Docker Desktop פועל:

```sh
docker build -t moodle-core-load:local ./backend-core
export CORE_LOAD_IMAGE=moodle-core-load:local
export CORE_LOAD_WORKERS=3
export LOGIN_LOAD_PASSWORD="$(openssl rand -hex 16)"
docker compose --env-file /dev/null -f docker-compose.login-load.yml run --rm load --strict
docker compose --env-file /dev/null -f docker-compose.login-load.yml down
unset LOGIN_LOAD_PASSWORD CORE_LOAD_IMAGE CORE_LOAD_WORKERS
```

התוצאה היא JSON ובו ספירת תגובות, אחוז שגיאות, Timeout וזמני תגובה. `--strict` מחזיר קוד יציאה 1 אם בקשה נכשלה או ארכה 2 שניות ומעלה. למדידת בסיס משתמשים ב־`CORE_LOAD_WORKERS=1` וב־`CORE_LOAD_SOURCE_DIR` שמצביע ל־`backend-core` בעותק נפרד של קומיט הבסיס.

הסקריפט `backend-core/scripts/load_login.py` מקבל גם סביבת טסט מקומית ב־`LOGIN_LOAD_TARGET=http://127.0.0.1:8000`. מצב זה דורש שה־Core המקומי מחובר למסד טסט עם 1,000 החשבונות הסינתטיים `load-1@example.invalid` עד `load-1000@example.invalid`. ברירת המחדל משתמשת בספק המדומה ובנתוני ה־Compose.

[AB#211](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/211/) · [AB#282](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/282/)
