# Courses Frontend

The courses feature provides the lecturer and student views for organizing
existing learning materials under course topics.

## Current behavior

- `CoursesWorkspace.jsx` lists the signed-in user's courses and loads the topics
  and materials of the selected one.
- The editing tools appear only when both the account role and the role in the
  selected course are lecturer or teaching assistant. This only controls the
  display: the courses service and the database check every action again.
- `CourseAssignmentsSection.jsx` lists the assignments of the selected course. The
  publishing form follows the same rule as the editing tools above. An assignment
  is shown as published only after the server saved it.
- `AssignmentGuidelines.jsx` downloads the guidelines file of an assignment, when it has one.
- `AssignmentSubmissionsSection.jsx` lets a lecturer or teaching assistant pick a course and an
  assignment, and lists the student, submission time and a short-lived file link of each submission.
- `SubmissionViewer.jsx` (US 116) shows a PDF or text submission inside the page, with next and previous buttons.
  `submissionFiles.js` loads the next two files in advance, straight from Supabase Storage, and keeps only the
  nearby files in memory. Other file types can only be downloaded.
- Every request sends the access token of the current login.
- `QuizzesSection.jsx` (US 59) is the quizzes screen. `CreateQuizForm.jsx` writes a multiple-choice quiz (its checks are
  in `quizDraft.js`), and `StaffQuizzes.jsx` lists the saved quizzes and opens them again. `quizzesApi.js` calls the server.
- `PublishQuizForm.jsx` (US 66) sets when a quiz opens and closes, and publishes it. `StudentQuizzes.jsx` lists the published
  quizzes, and its start button works only while the server says that the quiz is open. Times are sent in UTC.
  After the student submitted, the button opens the submission instead (known from the grade request).
- The lecturer view supports topic creation and assigning an existing material to a
  topic. It also shows the current assignment status.
- All members see topics with their assigned materials. Material links open
  `file_url` in a new tab when a URL is provided.
- `course-materials/CourseMaterialsList.jsx` lets a student download the materials of her courses (up to 25 MiB)
  through a short-lived link. `node src/features/courses/downloadPerformance.test.mjs` measures download time.
- `coursesApi.js` calls the courses service using `SERVICES.courses` from
  `src/api.js`. Configure `VITE_COURSES_API_URL` for the browser-accessible
  service URL.
- Topic and material list requests must return JSON arrays. HTTP errors,
  connection failures, and unexpected response shapes are surfaced in the UI.

## API contract

The frontend depends on the courses service endpoints documented in
`backend-courses/README.md`:

- `GET /api/courses/mine`
- `GET /api/courses/{course_id}/topics`
- `GET /api/courses/{course_id}/materials`
- `GET /api/courses/{course_id}/assignments`
- `GET /api/courses/{course_id}/assignments/{assignment_id}/guidelines/download`
- `POST /api/courses/{course_id}/assignments`
- `GET /api/courses/{course_id}/assignments/{assignment_id}/submissions`
- `GET /api/courses/submissions/{submission_id}/download` (also renews an expired link in the viewer)
- `POST /api/courses/{course_id}/topics`
- `GET` and `POST /api/courses/{course_id}/quizzes`, `GET /api/courses/{course_id}/quizzes/{quiz_id}`
- `PATCH /api/courses/{course_id}/quizzes/{quiz_id}/publish`, `GET /api/courses/{course_id}/quizzes/published`
- `GET /api/courses/{course_id}/quizzes/{quiz_id}/take`, `PUT .../answers`, `POST .../submit`
- `GET /api/courses/{course_id}/quizzes/{quiz_id}/grade`, `PATCH .../results/publish`
- `PATCH /api/courses/materials/{material_id}/topic`
- `POST /api/courses/{course_id}/assignments/{assignment_id}/submissions`
- `GET /api/courses/{course_id}/assignments/{assignment_id}/submissions/me`

The material list must provide `id`, `course_id`, `topic_id`, `title`,
`file_name`, `file_url`, and `created_at`. `topic_id` may be `null` when the
material has not been assigned. Existing materials are supplied by the
material-upload workflow; this feature does not upload files.
Submission file links are signed by the backend and expire after five minutes.
The download endpoint is for the AI service contract; calling it does not start
AI processing.

## Integration follow-ups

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
