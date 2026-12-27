import { SERVICES } from '../../api.js'
import { auth, requestArray } from './coursesApi.js'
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

// The published assignments of a course. The server returns them only to its members.
export function getAssignments(courseId, accessToken) {
  return requestArray(`/api/courses/${encodeURIComponent(courseId)}/assignments`, accessToken)
}

export async function publishAssignment(courseId, payload, accessToken) {
  let assignment
  try {
    assignment = await requestJson(
      `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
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
    throw error
  }

  if (!assignment?.id) { // only an answer with an ID confirms that it was saved
    throw new ServiceError(NOT_CONFIRMED)
  }
  return assignment
}
