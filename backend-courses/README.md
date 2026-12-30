# Team 1 Courses Service

The courses service manages course topics and assigns existing learning
materials to topics. It is a FastAPI service backed by shared Supabase
PostgreSQL tables.

- Service port: `8001`
- Docker container: `moodle-backend-courses`
- API prefix: `/api/courses`
- Interactive API docs: `http://localhost:8001/docs`

## Supabase setup

Set `SUPABASE_URL` and `SUPABASE_KEY` in the repository root `.env` before
starting the service. Use the placeholders in `.env.example` as a guide. Never
commit real credentials.

Run these SQL migrations in Supabase, in order:

1. `supabase/202612170001_team1_topics.sql`
2. `supabase/202612170002_team1_materials.sql`
3. `supabase/202612170003_team1_material_storage.sql`
4. `supabase/202612270001_team1_materials_access.sql` (also requires
   `202612140002_course_memberships.sql` and `202612160002_ai_feedback.sql`)
5. `supabase/202612270002_team1_assignments_access.sql` (also requires
   `007_team1_assignments.sql`)

If migration 1 or 2 is ever run again, run migration 4 after it: the older files
restore the old, open read policies. For the same reason, run migration 5 after
`007_team1_assignments.sql`.

The migrations create the `topics` and `materials` tables, enable row-level
security (RLS), reject whitespace-only topic titles, and add a foreign key from
materials to topics. Migration 4 protects the content by course membership:

| Who (active account) | Topics and materials | Files | Assignments |
|---|---|---|---|
| Course member, any role | read | open through a signed link | read |
| Lecturer or teaching assistant of the course | also add, and assign a material to a topic | upload through the service | also publish, in her own name |
| Admin, or anyone outside the course | no access | no access | no access |

Each file is stored as `<course_id>/<material_id>.<extension>`, and the database
accepts a new material only if its file is in the folder of the same course. Files
uploaded before migration 4 keep their old path and stay available to their
course. Course IDs are part of the file path, so use only English letters, digits,
`-` and `_` in them.

The service sends the user's own access token to Supabase, so the database
checks each action too, and no `service_role` key is needed. The storage
migration keeps the `course-materials` bucket private and limits upload and
cleanup-delete access to the configured authenticated uploader identity.

For assignment submissions (US #60), apply `004_profiles.sql` and
`202612140002_course_memberships.sql` before the submissions access migration.
Apply `007_team1_assignments.sql` if assignments are not installed yet, followed
by `008_team1_submissions.sql` and `202612200001_team1_submissions_access.sql`.
The first submission migration creates a private bucket with deny-all policies;
the second enables access for active course staff and lets a student read only
their own submission. Apply both migrations to enable the complete policy.

For uploads, create a dedicated Supabase Auth user and assign this server-managed
app metadata claim:

```json
{"storage_role": "course_materials_uploader"}
```

Set `SUPABASE_STORAGE_USER_EMAIL` and `SUPABASE_STORAGE_USER_PASSWORD` in the
courses service's local `.env` file. Docker Compose loads those credentials only
for `backend-courses`; do not put them in the shared root `.env`. The service
returns HTTP `503` if the uploader credentials or required claim are missing.
To let students submit (US #58), also run `202612200002_team1_submissions.sql`
after the two US #60 migrations. It adds the receipt columns to the same
`submissions` table and the function that saves a submission. Files go to the
private `submissions` bucket as `<course_id>/<assignment_id>/<student_id>/<file>`,
through the same server-only uploader identity.

## Run with Docker

From the repository root:

```powershell
docker compose up --build
```

Or start only the courses service and its dependency:

```powershell
docker compose up --build backend-courses backend-core
```

The service is available at `http://localhost:8001`. Changes under
`backend-courses/app` and `backend-courses/tests` are watched by Docker and
reload automatically.

## Availability (AB#280)

- **Recovery:** `docker-compose.yml` checks every service every 8 seconds and
  restarts it when the app inside it stops answering, in less than 60 seconds.
  This target is for a service that was already up. Until its first successful
  check a service gets 10 failures (about 80 seconds, up to 2 minutes if it
  hangs), so that a slow start is not mistaken for a crash.
- **Clean errors:** errors that no route handles become HTTP `503` (another
  server is down) or `500`, with a short message. Details go only to the log.
- **Monitor:** `docker compose --profile monitor up -d` also starts
  `availability-monitor`, which records once a minute which services answer. It
  is off by default; turn it on only on the computer that is being measured.
- **Monthly report:** `select * from public.service_availability_monthly;` in
  the Supabase SQL Editor. `meets_goal` compares with 99%, and
  `measured_percent` is how much of the month the monitor was running. Minutes
  in which Supabase itself did not answer are not recorded.
- **Setup, once:** run `supabase/202612270004_team1_service_availability.sql`.
  Then an administrator creates a dedicated Supabase Auth user with the app
  metadata `{"machine_role": "availability_monitor"}`. Only this user can record
  checks. Copy `monitor/.env.example` to `monitor/.env` (git ignores it) and
  fill in the user's email and password. Only the monitor's container gets them.

## Run tests

With a local virtual environment:

```powershell
cd backend-courses
python -m pytest -q
```

With Docker Compose running:

```powershell
docker compose exec backend-courses pytest -q
```

## API contract

### Health check

`GET /health`

Example response:

```json
{
  "status": "ok",
  "service": "backend-courses"
}
```

### Service ping

`GET /api/courses/ping`

Example response:

```json
{
  "domain": "courses",
  "pong": true
}
```

### List my courses

`GET /api/courses/mine`

Returns the signed-in user's courses, with her role in each one:

```json
[{"id": "course-1", "title": "Software Engineering", "role": "lecturer"}]
```

A user without courses gets an empty array. All the endpoints below require an
`Authorization: Bearer <access token>` header. Without a valid token they return
`401`, and a user without the required role in the course gets `403`.

### Create a topic

`POST /api/courses/{course_id}/topics`

Request:

```json
{
  "title": "Introduction"
}
```

Successful response, HTTP `201`:

```json
{
  "id": "topic-1",
  "course_id": "course-1",
  "title": "Introduction",
  "created_at": "2026-11-30T12:00:00Z"
}
```

An empty or whitespace-only title returns HTTP `400` with a localized
validation message. A title matching an existing topic in the same course
after trimming whitespace and ignoring case also returns HTTP `400` with a
localized duplicate-title message. Duplicate detection currently runs in the
service before insertion; it is not backed by a database uniqueness
constraint.

### Read the grade log (admins only)

`GET /api/courses/audit-logs` with `Authorization: Bearer <token>`

Every save of a grade or feedback, newest first, from `grade_audit_logs`. The rows
are written by a database trigger on the AI team's `ai_feedback` table. Run first, in
order: `supabase/202612270003_team1_grade_audit_log.sql` and
`supabase/202612270005_team1_log_feedback_saves.sql`.

Optional filters: `submission_id`, `date_from` (included) and `date_to` (not
included). Dates need a time zone, for example `2026-12-27T00:00:00Z`.
`limit` is 1 to 500, default 100. For the next page send `before` with the
`next_before` of the last answer.

```json
{"rows": [{"id": 7, "submission_id": "s1", "action": "grade_change", "previous_grade": 70, "new_grade": 85}], "next_before": null}
```

(The row is shortened here. All the columns of the table are returned.)

`401` no valid token, `403` not an active admin, `422` invalid filter, `503` the
role cannot be checked or Supabase is not configured, `502` the log cannot be read.

### List topics

`GET /api/courses/{course_id}/topics`

Returns a JSON array, ordered by `created_at` in ascending order. Each topic
contains `id`, `course_id`, `title`, and `created_at`. An empty course returns
an empty array.

Example:

```json
[
  {
    "id": "topic-1",
    "course_id": "course-1",
    "title": "Introduction",
    "created_at": "2026-11-30T12:00:00Z"
  }
]
```

### List materials

`GET /api/courses/{course_id}/materials`

Returns a JSON array ordered by `created_at` in ascending order. An empty
course returns an empty array.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Existing material identifier |
| `course_id` | string | Identifier of the owning course |
| `topic_id` | string or `null` | Assigned topic, or `null` when unassigned |
| `title` | string | Display title |
| `file_name` | string | Original or display file name |
| `file_url` | string | URL the frontend can open |
| `created_at` | timestamp | Creation time |

Example:

```json
[
  {
    "id": "material-1",
    "course_id": "course-1",
    "topic_id": null,
    "title": "Lecture slides",
    "file_name": "slides.pdf",
    "file_url": "https://example.com/slides.pdf",
    "created_at": "2026-11-30T12:00:00Z"
  }
]
```

The list endpoints return HTTP `503` when Supabase is not configured and
HTTP `502` for a Supabase HTTP error.

### Upload a material

`POST /api/courses/{course_id}/materials` accepts multipart form data with a
`title`, an optional `topic_id`, and a `file`. Uploads are limited to 25 MiB
and to the supported document and text formats shown by the frontend form.
The request requires an authenticated lecturer authorized for the course;
missing authentication returns `401`, unavailable authentication or course
authorization returns `503`, and other course users receive `403`.

The file is uploaded to the private `course-materials` bucket and its metadata
is saved to the `materials` table. If saving the metadata fails, the uploaded
object is removed.

### Download a material

`GET /api/courses/{course_id}/materials/{material_id}/download` requires an
authenticated student enrolled in the course and returns a short-lived signed
URL. The material lookup is scoped to the requested course.

### View one assignment and its guidelines file

`GET /api/courses/{course_id}/assignments/{assignment_id}` returns one assignment, and
`GET /api/courses/{course_id}/assignments/{assignment_id}/guidelines/download` returns a
five-minute signed URL for its guidelines file. Both are open to every member of the course.
Without a file the download answers `404`. These routes need
`supabase/202612290001_team1_assignment_guidelines.sql` (run it after migration 5). There is no
way to attach a file from the app yet.

### List assignment submissions

`GET /api/courses/{course_id}/assignments/{assignment_id}/submissions` requires
an active lecturer or teaching assistant with membership in the course. Each
result includes the student name, submission time, file name, and a
300-second signed `file_url` when a storage path is available.
All the links are signed in one request to Supabase (US 116), so the time does not
grow with every student. A file that is missing from the storage gets `null` instead
of failing the whole list.

### Download a submission for AI processing

`GET /api/courses/submissions/{submission_id}/download` requires a Bearer token
for an active student or course staff member. Students can download only their
own submission; lecturers and teaching assistants must belong to its course.
The response follows the AI service contract:

```json
{
  "download_url": "https://example.supabase.co/storage/v1/object/sign/submissions/...",
  "file_name": "answer.pdf",
  "expires_in": 300
}
```

The URL is freshly signed for five minutes. The API does not trigger AI
processing; the AI service consumes the download endpoint separately.

### Submit an assignment

`POST /api/courses/{course_id}/assignments/{assignment_id}/submissions` accepts
multipart form data with a `file` and requires an authenticated student enrolled
in the course. The assignment must exist in the requested course. Accepted
document/text types and uploads up to 5 MiB (the limit of the AI review) follow the material-upload
validation rules. A successful response contains the submission ID, course and
assignment IDs, filename, size, content type, submission timestamp, and status.
After the due date the answer is `410`. The service checks it before the upload, and the database checks it again when it saves.
If the database refuses the submission, the uploaded file is removed. If its answer is lost (for example a timeout), the
service looks for the saved submission and returns its receipt; otherwise it answers `502` and keeps the file, because
the submission may still be saved.

`GET /api/courses/{course_id}/assignments/{assignment_id}/submissions/me` returns
the current student's latest receipt for that assignment. Both the endpoint
query and submissions-table RLS scope results to the authenticated student.

### Assign a topic to a material

`PATCH /api/courses/materials/{material_id}/topic`

Request:

```json
{
  "topic_id": "topic-1"
}
```

The topic must belong to the same course as the material. The successful
response is the updated material record, including its new `topic_id`. The
frontend reloads the lists after assignment so the result remains visible
after a page refresh.

The endpoint returns HTTP `400` for an empty topic ID, HTTP `404` when the
material or topic does not exist (including a topic from another course),
HTTP `503` when Supabase is not configured, and HTTP `502` for a Supabase HTTP
error.

### Publish an assignment

`POST /api/courses/{course_id}/assignments`

```json
{
  "title": "Exercise 1",
  "instructions": "Solve questions 1-4",
  "due_date": "2027-01-10T10:00:00Z",
  "topic_id": null
}
```

Only an active lecturer or teaching assistant of the course may publish. The
service fills `created_by` from the login. A `topic_id` that is not in this course
returns `404`, and a missing or blank field returns `422`.

### List assignments

`GET /api/courses/{course_id}/assignments`

Returns the assignments of the course to its members, ordered by due date.

## Frontend integration boundaries

The frontend depends on the topic and material list endpoints returning JSON
arrays. Topic records contain `id`, `course_id`, `title`, and `created_at`;
material records follow the contract above. Assignment requests use the
`PATCH` endpoint and JSON body documented above.

The course list and the user's role in each course come from
`GET /api/courses/mine`. Course memberships are added by the project
administrator in the `course_memberships` table.

## Answering quizzes and quiz grades (US #67, US #68)

Run after `supabase/202612300004_team1_quiz_publish.sql`, in this order:
`supabase/202612300005_team1_quiz_taking.sql` and `supabase/202612300006_team1_quiz_grades.sql`.
Their tests are in `supabase/tests/team1_quiz_taking_test.sql` and `team1_quiz_grades_test.sql`.

| Request, under `/api/courses/{course_id}/quizzes/{quiz_id}` | Who | What |
|---|---|---|
| `GET /take` | enrolled student, while the quiz is open | questions without the correct answers, and the saved draft |
| `PUT /answers` | the same | saves `{"answers": {"question id": "option id"}}` |
| `POST /submit` | the same | saves the last answers and locks the quiz (409 the second time) |
| `GET /grade` | a student who submitted | her own grade, only after the results were published |
| `PATCH /results/publish` | course staff, after the quiz closed | lets the students see their grades |

A question gives one point unless `quiz_questions.points` says otherwise; there is no screen for it yet.
