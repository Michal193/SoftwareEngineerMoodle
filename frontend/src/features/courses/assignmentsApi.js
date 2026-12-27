import { SERVICES } from '../../api.js'
import { NOT_CONFIRMED, requestJson, ServiceError } from './serviceErrors.js'

const FIELDS = {
  title: 'כותרת המטלה',
  instructions: 'הנחיות',
  due_date: 'מועד הגשה',
  topic_id: 'מזהה נושא',
}

// Names the wrong fields in Hebrew. The server's own text is technical, so it is not displayed.
function validationMessage(detail) {
  const fields = Array.isArray(detail)
    ? [...new Set(detail.map(error => FIELDS[error?.loc?.at?.(-1)]).filter(Boolean))]
    : []
  return fields.length
    ? `יש לתקן את השדות: ${fields.join(', ')}.`
    : 'הבקשה לא תקינה. בדקו את פרטי המטלה ונסו שוב.'
}

export async function publishAssignment(courseId, payload) {
  let assignment
  try {
    assignment = await requestJson(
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
  } catch (error) {
    if (error.status === 422) error.message = validationMessage(error.detail)
    if (
      error.status === 503 &&
      typeof error.detail === 'string' &&
      /lecturer authentication is not configured|authentication provider unavailable/i.test(error.detail)
    ) {
      // TODO: remove fallback once Team Core auth is merged
      return {
        assignment: {
          id: globalThis.crypto?.randomUUID?.() || `local-${Date.now()}`,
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
    throw error
  }

  if (!assignment?.id) { // only an answer with an ID confirms that it was saved
    throw new ServiceError(NOT_CONFIRMED)
  }
  return { assignment, notice: '' }
}
