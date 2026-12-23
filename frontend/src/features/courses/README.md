# Courses Frontend

The courses feature provides the lecturer and student views for organizing
existing learning materials under course topics.

## Current behavior

- `CoursesWorkspace.jsx` loads topics and materials for the selected course ID.
- The course ID is currently entered manually and defaults to `course-1`.
- The lecturer/student switch is temporary and is not connected to an
  authenticated user's role.
- Lecturer mode supports topic creation and assigning an existing material to a
  topic. It also shows the current assignment status.
- Both modes show topics with their assigned materials. Material links open
  `file_url` in a new tab when a URL is provided.
- `coursesApi.js` calls the courses service using `SERVICES.courses` from
  `src/api.js`. Configure `VITE_COURSES_API_URL` for the browser-accessible
  service URL.
- Topic and material list requests must return JSON arrays. HTTP errors,
  connection failures, and unexpected response shapes are surfaced in the UI.

## API contract

The frontend depends on the courses service endpoints documented in
`backend-courses/README.md`:

- `GET /api/courses/{course_id}/assignments`
- `GET /api/courses/{course_id}/assignments/{assignment_id}`
- `GET /api/courses/{course_id}/assignments/{assignment_id}/guidelines/download`
- `GET /api/courses/{course_id}/topics`
- `GET /api/courses/{course_id}/materials`
- `POST /api/courses/{course_id}/assignments`
- `POST /api/courses/{course_id}/topics`
- `PATCH /api/courses/materials/{material_id}/topic`

The assignments section loads persisted assignments for a selected course in
student mode and preserves assignments published locally during the temporary
lecturer-auth fallback. Assignment details can request a short-lived signed
guidelines URL when a file is attached. These assignment reads require the
student's bearer token and verified course enrollment.

The material list must provide `id`, `course_id`, `topic_id`, `title`,
`file_name`, `file_url`, and `created_at`. `topic_id` may be `null` when the
material has not been assigned. Existing materials are supplied by the
material-upload workflow; this feature does not upload files.

## Integration follow-ups

- Replace the manual course ID with the course-selection API when available.
- Replace the temporary role switch with the authenticated user's role.
- Confirm that the material-upload service returns the material fields listed
  above and that its records are visible to the courses service.

These are dependencies on other teams' work; topic creation and material-topic
assignment are implemented by this feature.

## Build

From the repository root, with Docker Compose running:

```powershell
docker compose exec frontend npm run build
```

For a local build:

```powershell
cd frontend
npm install
npm run build
```
