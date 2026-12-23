import { SERVICES } from '../../api.js'

function validationMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map(error => {
        const location = Array.isArray(error.loc) ? error.loc.slice(1).join('.') : ''
        return [location, error.msg].filter(Boolean).join(': ')
      })
      .filter(Boolean)
      .join('; ')
  }
  return 'הבקשה לא תקינה. בדקו את פרטי המטלה ונסו שוב.'
}

async function responseBody(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

function statusMessage(status, fallback) {
  if (status === 401) return 'יש להתחבר מחדש כדי לצפות במטלות הקורס.'
  if (status === 403) return 'אין הרשאה לצפות במטלות הקורס. יש לוודא הרשמה לקורס.'
  if (status === 404) return 'המטלה או קובץ ההנחיות לא נמצאו.'
  if (status === 503) return 'בדיקת ההרשאות או שירות הקורסים אינם זמינים כרגע.'
  return fallback
}

async function requestAssignment(path, accessToken, fallback) {
  let response
  try {
    response = await fetch(`${SERVICES.courses}${path}`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
    })
  } catch (error) {
    throw new Error(`לא ניתן להתחבר לשירות הקורסים: ${error.message}`)
  }
  const body = await responseBody(response)
  if (!response.ok) {
    throw new Error(statusMessage(
      response.status,
      typeof body?.detail === 'string' ? body.detail : fallback,
    ))
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    throw new Error('שירות הקורסים החזיר תשובה לא תקינה.')
  }
  return body
}

export async function getAssignments(courseId, accessToken) {
  let response
  try {
    response = await fetch(
      `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments`,
      { headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined },
    )
  } catch (error) {
    throw new Error(`לא ניתן להתחבר לשירות הקורסים: ${error.message}`)
  }
  const body = await responseBody(response)
  if (!response.ok) {
    throw new Error(statusMessage(
      response.status,
      typeof body?.detail === 'string' ? body.detail : 'טעינת המטלות נכשלה.',
    ))
  }
  if (!Array.isArray(body)) {
    throw new Error('שירות הקורסים החזיר רשימת מטלות לא תקינה.')
  }
  return body
}

export function getAssignment(courseId, assignmentId, accessToken) {
  return requestAssignment(
    `/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}`,
    accessToken,
    'טעינת פרטי המטלה נכשלה.',
  )
}

export async function downloadAssignmentGuidelines(courseId, assignmentId, accessToken) {
  const result = await requestAssignment(
    `/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/guidelines/download`,
    accessToken,
    'הורדת הנחיות המטלה נכשלה.',
  )
  if (
    typeof result.download_url !== 'string' ||
    !result.download_url ||
    typeof result.file_name !== 'string' ||
    !result.file_name ||
    typeof result.expires_in !== 'number'
  ) {
    throw new Error('שירות הקורסים החזיר קישור הורדה לא תקין.')
  }
  return result
}

export async function publishAssignment(courseId, payload) {
  const response = await fetch(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: payload.title,
        instructions: payload.instructions,
        due_date: payload.due_date,
        topic_id: payload.topic_id || null,
      }),
    },
  )

  const body = await responseBody(response)
  if (response.status === 422) {
    throw new Error(validationMessage(body?.detail))
  }

  if (
    response.status === 503 &&
    typeof body?.detail === 'string' &&
    /lecturer authentication is not configured|authentication provider unavailable/i.test(body.detail)
  ) {
    // TODO: remove fallback once Team Core auth is merged
    return {
      assignment: {
        id: `local-${globalThis.crypto?.randomUUID?.() || Date.now()}`,
        course_id: courseId,
        title: payload.title,
        instructions: payload.instructions,
        due_date: payload.due_date,
        topic_id: payload.topic_id || null,
        created_at: new Date().toISOString(),
      },
      notice: 'האימות עדיין אינו זמין. המטלה נשמרה מקומית לתצוגה זמנית בלבד.',
    }
  }

  if (!response.ok) {
    const message = typeof body?.detail === 'string'
      ? body.detail
      : `שמירת המטלה נכשלה (שגיאה ${response.status}).`
    throw new Error(message)
  }

  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    throw new Error('השרת החזיר תשובה לא תקינה לאחר פרסום המטלה.')
  }

  return { assignment: body, notice: '' }
}
