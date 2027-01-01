// Course management for admins (AB#246, AB#255). Every request sends the admin's token.
import { SERVICES } from '../../api.js'
import { NO_PERMISSION } from '../../noPermission.js'

const UNAVAILABLE = 'שירות הקורסים אינו זמין כרגע. נסו שוב מאוחר יותר.'
const NOT_CONFIRMED = 'לא התקבל אישור שהקורס נשמר. בדקו את רשימת הקורסים לפני שמנסים שוב.'

// `code` is the server's code (LECTURER_INACTIVE...) or SESSION_EXPIRED.
export class CourseAdminError extends Error {
  constructor(message, code = '') {
    super(message)
    this.code = code
  }
}

async function call(path, session, method = 'GET', body) {
  let response
  try {
    response = await fetch(`${SERVICES.courses}/api/courses/admin${path}`, {
      method,
      headers: { Authorization: `Bearer ${session.access_token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
      cache: 'no-store',
    })
  } catch {
    throw new CourseAdminError(body ? NOT_CONFIRMED : UNAVAILABLE)
  }
  const data = await response.json().catch(() => null)
  if (response.status === 401) throw new CourseAdminError('ההתחברות הסתיימה. יש להתחבר מחדש.', 'SESSION_EXPIRED')
  if (!response.ok) {
    const detail = data?.detail
    if (detail?.code) throw new CourseAdminError(detail.message, detail.code)
    if (response.status === 403) throw new CourseAdminError(NO_PERMISSION)
    throw new CourseAdminError(response.status < 500 && typeof detail === 'string' ? detail : UNAVAILABLE)
  }
  if (method === 'GET' && !Array.isArray(data)) throw new CourseAdminError(UNAVAILABLE)
  return data
}

export const getActiveLecturers = session => call('/lecturers', session)
export const getManagedCourses = session => call('/courses', session)
export const saveCourse = (session, courseId, title, lecturerId) => call(
  courseId ? `/courses/${encodeURIComponent(courseId)}` : '/courses', session, courseId ? 'PUT' : 'POST',
  { title, lecturer_id: lecturerId })
