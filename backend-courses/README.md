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

The migrations create the `topics` and `materials` tables, enable row-level
security (RLS), reject whitespace-only topic titles, and add a foreign key from
materials to topics. The topic and material table policies are permissive demo
policies; they do not provide user- or course-based authorization. The storage
migration keeps the `course-materials` bucket private and limits upload and
cleanup-delete access to the configured authenticated uploader identity.

For uploads, create a dedicated Supabase Auth user and assign this server-managed
app metadata claim:

```json
{"storage_role": "course_materials_uploader"}
```

Set `SUPABASE_STORAGE_USER_EMAIL` and `SUPABASE_STORAGE_USER_PASSWORD` in the
courses service's local `.env` file. Docker Compose loads those credentials only
for `backend-courses`; do not put them in the shared root `.env`. The service
returns HTTP `503` if the uploader credentials or required claim are missing.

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

## Frontend integration boundaries

The frontend depends on the topic and material list endpoints returning JSON
arrays. Topic records contain `id`, `course_id`, `title`, and `created_at`;
material records follow the contract above. Assignment requests use the
`PATCH` endpoint and JSON body documented above.

The frontend currently uses a manually entered course ID and a temporary
lecturer/student switch. Course selection and authenticated role information
are external integration dependencies and are not provided by these
topic/material endpoints.
