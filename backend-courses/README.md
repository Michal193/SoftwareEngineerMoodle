# Team 1 Courses Service

The courses service manages course topics and assigns learning materials to topics. It is a FastAPI service backed by shared Supabase PostgreSQL tables.

- Service port: `8001`
- Docker container: `moodle-backend-courses`
- API prefix: `/api/courses`
- Interactive API docs: `http://localhost:8001/docs`

## Supabase setup

Set `SUPABASE_URL` and `SUPABASE_KEY` in the repository root `.env` before starting the service. Use the same placeholder conventions as `.env.example` and never commit real credentials.

Run these SQL migrations in Supabase, in order:

1. `supabase/002_team1_topics.sql`
2. `supabase/003_team1_materials.sql`

The migrations create the `topics` and `materials` tables, enable RLS, add public read/insert/update policies required by the demo service, and add the topic-title and material-to-topic constraints.

## Run with Docker

From the repository root:

```powershell
docker compose up --build
```

Or start only the courses service and its dependency:

```powershell
docker compose up --build backend-courses backend-core
```

The courses service is available at `http://localhost:8001`. App changes under `backend-courses/app` and `backend-courses/tests` are watched by Docker and reload automatically.

## Run pytest

With a local virtual environment:

```powershell
cd backend-courses
python -m pytest -q
```

With Docker Compose running:

```powershell
docker compose exec backend-courses pytest -q
```

## Implemented endpoints

### Health check

`GET /health`

Example response:

```json
{
  "status": "ok",
  "service": "backend-courses"
}
```

### Courses service ping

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

Example request:

```json
{
  "title": "Introduction"
}
```

Example response, HTTP `201`:

```json
{
  "id": "topic-1",
  "course_id": "course-1",
  "title": "Introduction",
  "created_at": "2026-11-30T12:00:00Z"
}
```

An empty or whitespace-only title returns HTTP `400` with:

```json
{
  "detail": "חובה להזין שם לנושא"
}
```

### List topics for a course

`GET /api/courses/{course_id}/topics`

Example response:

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

Topics are ordered by `created_at` in ascending order.

### List materials for a course

`GET /api/courses/{course_id}/materials`

Example response, HTTP `200`:

```json
[
  {
    "id": "material-1",
    "course_id": "course-1",
    "topic_id": "topic-1",
    "title": "Lecture slides",
    "file_name": "slides.pdf",
    "file_url": "https://example.com/slides.pdf",
    "created_at": "2026-11-30T12:00:00Z"
  }
]
```

Materials are ordered by `created_at` in ascending order. The endpoint returns HTTP `503` when Supabase is not configured and HTTP `502` for a Supabase HTTP error.

### Assign a topic to a material

`PATCH /api/courses/materials/{material_id}/topic`

Example request:

```json
{
  "topic_id": "topic-1"
}
```

Example response:

```json
{
  "id": "material-1",
  "course_id": "course-1",
  "topic_id": "topic-1",
  "title": "Lecture slides",
  "file_name": "slides.pdf",
  "file_url": "https://example.com/slides.pdf",
  "created_at": "2026-11-30T12:00:00Z"
}
```

The topic must belong to the material's course. The endpoint returns HTTP `400` for an empty topic ID, HTTP `404` when the material or topic does not exist, HTTP `503` when Supabase is not configured, and HTTP `502` for a Supabase HTTP error.
