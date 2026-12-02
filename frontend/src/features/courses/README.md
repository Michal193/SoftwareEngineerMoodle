# Courses Frontend

The courses feature contains:

- `coursesApi.js`: API functions for topics and materials.
- `CoursesWorkspace.jsx`: lecturer and student course UI.

API calls use `SERVICES.courses` from `src/api.js`, so the courses
service URL comes from `VITE_COURSES_API_URL`.

The lecturer/student toggle is temporary until authentication and role
management are available. Lecturer mode can create topics and assign
materials to topics. Student mode only shows topics and assigned materials.

Data is loaded from the backend after page changes and mutations, so
assignments persist through Supabase and remain visible after refresh.

Run the frontend build from the repository root:

```powershell
docker compose exec frontend npm run build
```
