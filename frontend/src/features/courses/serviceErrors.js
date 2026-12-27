// AB#281: one place that turns a failed request into a clear Hebrew message.
// The user never sees an HTTP number, raw JSON or the browser's own error text.

export const UNAVAILABLE = 'השירות אינו זמין כרגע. נסו שוב בעוד מספר דקות.'
export const NOT_CONFIRMED = 'לא התקבל אישור שהפעולה נשמרה. רעננו ובדקו לפני שמנסים שוב.'
const REJECTED = 'לא ניתן לבצע את הפעולה. בדקו את הפרטים ונסו שוב.'

const MESSAGES = {
  401: 'לא ניתן לאמת את ההתחברות. התחברו מחדש ונסו שוב.',
  403: 'אין לך הרשאה לבצע את הפעולה הזאת.',
  404: 'המידע המבוקש לא נמצא.',
  413: 'הקובץ גדול מדי.',
  429: 'נשלחו יותר מדי בקשות. נסו שוב בעוד דקה.',
}

export class ServiceError extends Error {
  // status 0 means that no answer arrived (no network, or the request timed out).
  constructor(message, status = 0) {
    super(message)
    this.name = 'ServiceError'
    this.status = status
  }
}

// Our services write some messages in Hebrew for the user. Other texts are meant for developers.
function hebrewDetail(status, detail) {
  return status < 500 && typeof detail === 'string' && /[א-ת]/.test(detail) ? detail : ''
}

export function messageFor(status, detail) {
  if (status >= 500) return UNAVAILABLE
  return hebrewDetail(status, detail) || MESSAGES[status] || REJECTED
}

// Sends a request and returns the JSON answer, or throws a ServiceError that is safe to display.
export async function requestJson(url, options = {}, { timeoutMs = 15000 } = {}) {
  const isRead = !options.method || options.method === 'GET'
  let response
  let data
  try {
    response = await fetch(url, { ...options, signal: AbortSignal.timeout(timeoutMs) })
    data = await response.json().catch(error => {
      // A connection lost in the middle of the answer is not the same as an answer without JSON.
      if (error instanceof SyntaxError) return null
      throw error
    })
  } catch {
    // After a write we cannot know whether the server saved it, so we do not claim either way.
    throw new ServiceError(isRead ? UNAVAILABLE : NOT_CONFIRMED)
  }
  if (!response.ok) {
    const error = new ServiceError(messageFor(response.status, data?.detail), response.status)
    error.detail = data?.detail // for code that translates a known answer; never display it
    throw error
  }
  return data
}
