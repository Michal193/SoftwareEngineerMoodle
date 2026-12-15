export const REGISTRATION_NOTICE = 'בקשת ההרשמה התקבלה. אם נדרש אימות כתובת, בדקו את תיבת הדואר.'
const UNAVAILABLE = 'שירות ההרשמה אינו זמין כרגע. נסו שוב מאוחר יותר.'
export const PASSWORD_HINT = 'הסיסמה חייבת להכיל לפחות 8 תווים, אותיות ומספרים'

export class EmailAlreadyRegisteredError extends Error {
  constructor() {
    super('כתובת האימייל כבר רשומה במערכת. נסי להתחבר.')
  }
}

export function validPassword(password) {
  const length = Array.from(password).length
  return length >= 8 && length <= 1024 && /\p{L}/u.test(password) && /\p{Nd}/u.test(password)
}

export async function register(baseUrl, firstName, lastName, nationalId, email, password, fetcher = fetch, signal) {
  let response
  try {
    response = await fetcher(`${baseUrl}/api/core/auth/register`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ first_name: firstName.trim(), last_name: lastName.trim(), national_id: nationalId, email: email.trim(), password }),
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000), cache: 'no-store',
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error(UNAVAILABLE)
  }
  if (response.status === 409) throw new EmailAlreadyRegisteredError()
  if (response.status === 422) throw new Error('בדקו את השם, תעודת הזהות, האימייל והסיסמה שהזנתם.')
  if (response.status !== 202) throw new Error(UNAVAILABLE)
  let data
  try { data = await response.json() } catch { throw new Error(UNAVAILABLE) }
  if (data?.status !== 'accepted') throw new Error(UNAVAILABLE)
  return REGISTRATION_NOTICE
}
