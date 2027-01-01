// The time window in which a published quiz can be answered (US 66).
export const STATUS_TEXT = { draft: 'טיוטה', upcoming: 'טרם נפתח', open: 'פתוח', closed: 'סגור' }

// Only for the staff list. For students the server decides, because a computer's clock may be wrong.
export function quizStatus(quiz, now = Date.now()) {
  if (!quiz.is_published) return 'draft'
  if (now < Date.parse(quiz.opens_at)) return 'upcoming'
  return now < Date.parse(quiz.closes_at) ? 'open' : 'closed'
}

export const formatTime = value =>
  new Date(value).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })

// UTC from the server -> the text of <input type="datetime-local">, which is in local time.
export function toLocalInput(value) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

// Checks the two local times. Returns { error } or { opensAt, closesAt } in UTC.
export function parseWindow(opens, closes) {
  const opensAt = new Date(opens)
  const closesAt = new Date(closes)
  if (Number.isNaN(opensAt.getTime()) || Number.isNaN(closesAt.getTime())) {
    return { error: 'יש לבחור תאריך ושעה לפתיחה ולסגירה.' }
  }
  if (closesAt <= opensAt) return { error: 'מועד הסגירה חייב להיות אחרי מועד הפתיחה.' }
  return { opensAt: opensAt.toISOString(), closesAt: closesAt.toISOString() }
}
