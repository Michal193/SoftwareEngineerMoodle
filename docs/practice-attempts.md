# AB#136 Practice attempts

Apply `supabase/202612150001_practice_attempts.sql` after `004_profiles.sql` and
`202612140002_course_memberships.sql`. Configure the Supabase service-role JWT
as `SUPABASE_AI_SERVICE_ROLE_KEY` in the backend-ai server environment. For local
Docker Compose, export it in the shell launching the service. Keep it out of
the shared `.env` and the frontend. `SUPABASE_KEY` continues to authenticate the
caller's session with Supabase Auth.

- `practice_attempts.id` is the existing API's `attempt_id`. The row holds the
  verified `user_id`, `course_id`, optional `topic_id`, mode, and source.
  Real courses use `course_memberships` for access. Demo course IDs come from
  backend-ai's demo catalog, and `source` distinguishes them from real courses.
- `practice_attempt_questions` holds the generated questions and answer key.
  Its primary key is `(attempt_id, position)`. The zero-based position is the
  question ID returned by the API.
- `POST /api/ai/practice/attempts/{attempt_id}/submit` checks ownership, expiry,
  and course access. It stores the first submitted answers and result atomically.
  Retries during the two-hour attempt window return that result. The response
  includes `wrongAnswers` with `questionId`, `questionText`, `studentAnswer`,
  `correctAnswer`, and `explanation`.
- For #11, add explanations in backend-ai after the existing submission call
  succeeds, using its `wrongAnswers`. Keep the same `attempt_id` and submit
  endpoint. Neither table nor either RPC is available to browser roles.

The existing generation rate limit still runs per backend worker.
