# Task #191: Activity data collection QA

## Scope and scenarios

Automated coverage in `backend-analytics/tests/test_activity_qa.py` exercises the activity API through authentication, enrollment verification, service validation, repository serialization, and a mocked Supabase insert:

- All four supported event types: `course_view`, `material_view`, `material_click`, and `material_download`.
- Authenticated student identity, trimmed course ID, material ID, event type, free-form metadata (including `duration_seconds` and `dwell_seconds`), and user token are preserved in the insert and response.
- Unknown event types and blank course IDs return 422 without a write.
- Spoofed `student_id` values in either the request field or metadata return 403 without a write.
- Missing/invalid authentication returns 401; rejected enrollment returns 403; unavailable enrollment verification returns 503. Each case is checked for no write.

The current model defines `metadata` as an unrestricted object; it does not define duration fields or their validation rules. The QA test verifies that provided duration metadata is preserved, but does not impose negative/invalid-duration behavior that is not part of the current contract.

## Automated results

- Focused QA tests: **13 passed**.
- Full analytics suite: **161 passed, 0 failed**, with one dependency deprecation warning.
- `docker compose run --rm backend-analytics pytest` could not start because Docker Desktop's Linux engine was unavailable. The same suite passed locally with the service's Python dependencies.
- No frontend test was run: the engagement/dashboard frontend is not present on `main`.

## Manual checklist

- [ ] Apply `supabase/008_student_activity_logs.sql` in a non-production Supabase project and verify RLS is enabled.
- [ ] Once authoritative enrollment verification is integrated, log in as an enrolled student and inspect browser requests and matching `student_activity_logs` rows for each event type.
- [ ] Repeat with a different student identity and an unenrolled course; verify requests are denied and no rows are written.
- [ ] Verify the student cannot read another student's activity rows under RLS.
- [ ] After the engagement API and lecturer dashboard are merged, seed repeated and distinct viewers, then compare API aggregation and displayed unique-viewer, view-count, and dwell-time values.

## Open dependencies / limitations

- `verify_student_course_enrollment` in the analytics API currently fails closed because no authoritative Core/Courses enrollment verifier is available. The migration also documents that its RLS policies enforce ownership, not course membership. Live enrolled-course E2E cannot pass until that integration exists.
- At the inspected `main` revision, `backend-analytics/tests/test_engagement_metrics.py`, `EngagementMetricsWidget.jsx`, `CourseAnalyticsDashboard.jsx`, and `courseAnalyticsApi.js` are absent. The engagement aggregation service and endpoint are also absent; therefore this QA task does not fabricate tests or implementations for the unmerged PR #30/#31 work.
- Because those aggregation and UI components are not on `main`, unique-viewer aggregation and lecturer display were not verified here.
