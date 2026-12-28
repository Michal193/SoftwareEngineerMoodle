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

export async function publishAssignment(courseId, payload, accessToken) {
  const response = await fetch(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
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

  if (response.status === 503) {
    throw new Error('שירות פרסום המטלות אינו זמין כרגע. המטלה לא נשמרה; נסו שוב לאחר חיבור השירות.')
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
