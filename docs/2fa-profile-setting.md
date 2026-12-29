# AB#244 — 2FA profile setting
Adds a protected, false-by-default profile flag, a shared email OTP service, and authenticated enrollment and settings endpoints under `/api/core/auth/2fa`. A user can activate only their own preference after verifying a code tied to their Auth session. Disabling an active preference requires a verified session.

Apply profile migration `202612270005` before the challenge and assurance migrations. The application keeps enrollment unavailable until login verification is part of the installed stack. Keep the application and database rollout flags disabled until the full chain is reviewed and validated in QA.
