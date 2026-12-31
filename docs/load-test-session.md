# תפוגת טוקן, cache ובדיקת עומס – AB#248, AB#258, AB#261 (יעל)
**סיפור:** 104

## המדיניות
| נושא | ערך | איפה |
|---|---|---|
| גיל מרבי של טוקן | 15 דקות (900 שניות) | `ACCESS_TOKEN_MAX_AGE_SECONDS`, `app/data/token_age.py` |
| קוד 2FA | 5 דקות (300 שניות), בנפרד מהטוקן | הקבוע `TWO_FA_CODE_TTL_SECONDS`, לשימוש משימה 5.1 (עדי) |
| cache של "למי שייך הטוקן" | 30 שניות, ולא יותר מיתרת חיי הטוקן | `SESSION_CACHE_TTL_SECONDS`, `app/data/session_cache.py` |

התפקיד והסטטוס **לא** נשמרים ב-cache. הם נקראים בכל בקשה, ולכן חסימת חשבון תקפה מיד.

**נדרש גם ב-Supabase:** הבדיקה בקוד קיימת רק ב-`backend-core`. כדי שהתפוגה תחול בכל השירותים צריך להגדיר בפרויקט את ה-JWT expiry ל-900 שניות.

## מדידה
`cd backend-core && python scripts/load_test_session.py`

סביבה: מכונת לינוקס עם 2 ליבות, Python 3.13, 27/12/2026. הכול מקומי: תחליף ל-Supabase שעונה אחרי 80 מ"ש קבועות. **זו לא מדידה של Supabase האמיתי**, אלא של התקורה של הקוד שלנו.

```
requests=400 concurrency=20 provider delay=80 ms (stand-in, local)

| scenario | requests | p50_ms | p95_ms | mean_ms | req_per_s | errors | error_rate_pct | provider_auth_calls | provider_profile_calls |
|---|---|---|---|---|---|---|---|---|---|
| cache OFF (before #258) | 400 | 167.9 | 179.3 | 169.1 | 114.6 | 0 | 0.0 | 400 | 400 |
| cache ON, 30 s (after #258) | 400 | 85.0 | 98.2 | 93.0 | 139.3 | 0 | 0.0 | 18 | 400 |

Session expiry checks (maximum age set to 3 s for the test):
  [PASS] fresh token accepted (and cached) (200, 200)
  [PASS] same token after it passed the maximum age -> 401 although cached and provider says yes (401)
  [PASS] token already too old -> 401 without asking the provider (401, provider calls +0)
  [PASS] no token -> 401 (401)
```

**תוצאה:** עבר. הזמן החציוני ירד מ-167.9 ל-85.0 מ"ש, ופניות האימות לספק ירדו מ-400 ל-18, בלי שגיאות.
שתי השורות נמדדו עם לקוח HTTP משותף (`app/data/http_client.py`), ולכן הטבלה מראה רק את תרומת ה-cache.

## ניתוק סשן
- שרת: ארבע הבדיקות שלמעלה, ו-`tests/test_token_policy_and_cache.py`.
- ממשק: `frontend/src/App.roles.test.jsx` (יציאה ממסך מוגן בתום 15 דקות, ובתשובת 401).
- דחיית קוד 2FA אחרי 5 דקות **לא נבדקה**: הזרימה עצמה עוד לא קיימת (משימה 243).
