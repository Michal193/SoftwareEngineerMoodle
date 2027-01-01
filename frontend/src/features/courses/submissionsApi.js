import { SERVICES } from '../../api.js'
import { NO_PERMISSION } from '../../noPermission.js'

const errorMessages = {
  401: 'נדרשת התחברות כדי לצפות בהגשות.',
  403: NO_PERMISSION,
  422: 'פרטי הקורס או המטלה אינם תקינים.',
  502: 'אירעה שגיאה בקבלת נתוני ההגשות.',
  503: 'שירות ההרשאות או ההגשות אינו זמין כרגע.',
}

function isSubmission(value) {
  return value !== null
    && typeof value === 'object'
    && typeof value.id === 'string'
    && typeof value.assignment_id === 'string'
    && typeof value.course_id === 'string'
    && typeof value.student_id === 'string'
    && typeof value.student_name === 'string'
    && (value.file_name === null || typeof value.file_name === 'string')
    && typeof value.submitted_at === 'string'
    && !Number.isNaN(Date.parse(value.submitted_at))
    && (value.file_url === null || typeof value.file_url === 'string')
}

function validationDetails(detail) {
  if (typeof detail === 'string' && detail.trim()) return ` ${detail}`
  if (!Array.isArray(detail)) return ''

  const messages = detail
    .map(item => {
      if (typeof item === 'string') return item
      if (item && typeof item.msg === 'string') return item.msg
      return ''
    })
    .filter(Boolean)

  return messages.length ? ` ${messages.join(' ')}` : ''
}

export async function fetchAssignmentSubmissions({ courseId, assignmentId, accessToken }) {
  const headers = { Accept: 'application/json' }
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`

  let response
  try {
    response = await fetch(
      `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/submissions`,
      { method: 'GET', headers },
    )
  } catch {
    throw new Error('לא ניתן להתחבר לשירות ההגשות. נסו שוב מאוחר יותר.')
  }

  let body
  try {
    body = await response.json()
  } catch {
    body = null
  }

  if (!response.ok) {
    const message = errorMessages[response.status] || 'אירעה שגיאה בטעינת ההגשות.'
    const details = response.status === 422 ? validationDetails(body?.detail) : ''
    throw new Error(`${message}${details}`)
  }

  if (!Array.isArray(body) || !body.every(isSubmission)) {
    throw new Error('התקבלה תשובה לא תקינה משירות ההגשות.')
  }

  return body
}
