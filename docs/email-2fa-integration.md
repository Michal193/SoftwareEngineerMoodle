# Email 2FA integration for Core

Work items: [AB#244](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/244/), [AB#253](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/253/), [AB#243](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/243/), [AB#252](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/252/) and [AB#260](https://dev.azure.com/SoftwareEngineerMoodle/moodle/_workitems/edit/260/).

## Client contract

The settings UI renders when the Core profile response contains a boolean `is_2fa_enabled`. Core should expose that field once enrollment and enforcement are available. The login form continues to accept the existing session response for users with 2FA disabled.

| Request | Authentication | Expected response |
|---|---|---|
| `POST /api/core/auth/login` | Username and password | Regular session for an account without 2FA. With 2FA, `{status: "PENDING_2FA", challenge_id, retry_after_seconds}`. |
| `POST /api/core/auth/2fa/login/verify` | `challenge_id` and six-digit `code` | Regular session after successful verification. |
| `POST /api/core/auth/2fa/login/resend` | `challenge_id` | A pending challenge with its new cooldown. |
| `POST /api/core/auth/2fa/enrollment/start` | Verified own bearer session | Pending enrollment challenge. |
| `POST /api/core/auth/2fa/enrollment/verify` | Verified own bearer session plus challenge and code | `{is_2fa_enabled: true}` after the change commits. |
| `POST /api/core/auth/2fa/enrollment/resend` | Verified own bearer session plus challenge | Pending enrollment challenge with its new cooldown. |
| `DELETE /api/core/auth/2fa/settings` | Verified own bearer session | `{is_2fa_enabled: false}` after the change commits. |

The client recognizes `detail.code` values `OTP_INVALID`, `OTP_EXPIRED`, `OTP_TOO_MANY_ATTEMPTS` and `OTP_COOLDOWN`. For a cooldown, `detail.retry_after_seconds` displays the remaining wait. Inactive accounts continue to receive their separate message before any challenge is issued. Pending challenges are kept in component memory and contain no access or refresh token.

## Server and rollout requirements

- Keep challenges in a private server datastore. Bind each challenge to its purpose, account and verified session, enforce a five-minute lifetime, limit failed attempts, and consume the challenge atomically. Resend must replace the previous code without resetting the failure limit and must enforce a cooldown. Send email to the address read by the server from the verified account.
- Agree on a common session-assurance check before enabling email 2FA on real accounts. Courses, AI and Analytics currently call Supabase Auth directly, and Supabase RLS checks provider tokens. With those paths in place, withholding a token in Core alone would leave protected data accessible through paths that only verify the first factor. The design must cover all of those paths, including direct Supabase reads and Storage where applicable. [Supabase MFA and RLS](https://supabase.com/docs/guides/database/postgres/row-level-security#multi-factor-authentication)
- Exercise an enrolled synthetic account end to end. Confirm rejection after password only, successful authorized access after OTP, and rejection of expired, replaced or reused codes. Verify concurrent submissions and recheck account status before releasing a session.

This draft adds a profile-schema migration and UI flows tested with mocked responses. It can be reviewed alongside the server contract while the server and QA work continue.
