# Courses service configuration

Course file uploads use a private `course-materials` Storage bucket. Apply the
Team 1 topic/material migrations before `supabase/006_team1_material_storage.sql`.

Create a dedicated Supabase Auth user for Storage operations and assign this
server-managed app metadata claim:

```json
{"storage_role": "course_materials_uploader"}
```

The migration grants that identity insert and cleanup-delete access only in the
`course-materials` bucket. It does not grant anonymous Storage access or file
downloads. Copy this directory's `.env.example` to `.env` and set the real
uploader email and password there. Docker Compose loads that optional file only
for `backend-courses`; do not put these credentials in the shared root `.env`.
The backend returns HTTP 503 when the uploader credentials are missing or the
configured identity lacks the required claim.
