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
4. `supabase/202612200002_team1_submissions.sql`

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
The submissions migration adds a separate private `assignment-submissions`
bucket with the same size and MIME restrictions. It uses the same server-only
uploader identity and does not require the service-role key. The submission
table deliberately has no foreign keys to Core identity tables or the
not-yet-merged US 56 assignment table; its authenticated write RPC verifies the
student identity, enrollment, and assignment/course pair.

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

### Submit an assignment

`POST /api/courses/{course_id}/assignments/{assignment_id}/submissions` accepts
multipart form data with a `file` and requires an authenticated student enrolled
in the course. The assignment must exist in the requested course. Accepted
document/text types and uploads up to 25 MiB follow the material-upload
validation rules. A successful response contains the submission ID, course and
assignment IDs, filename, size, content type, submission timestamp, and status.
If saving the receipt fails after storage upload, the uploaded object is removed.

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

## Frontend integration boundaries

The frontend depends on the topic and material list endpoints returning JSON
arrays. Topic records contain `id`, `course_id`, `title`, and `created_at`;
material records follow the contract above. Assignment requests use the
`PATCH` endpoint and JSON body documented above.

The frontend currently uses a manually entered course ID and a temporary
lecturer/student switch. Course selection and authenticated role information
are external integration dependencies and are not provided by these
topic/material endpoints.
