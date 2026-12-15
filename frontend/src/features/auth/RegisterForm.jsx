import { useEffect, useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import { EmailAlreadyRegisteredError, PASSWORD_HINT, register, validPassword } from './register.js'

export default function RegisterForm({ onRegistered }) {
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [nationalId, setNationalId] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [emailConflict, setEmailConflict] = useState(false)
  const [pending, setPending] = useState(false)
  const submitting = useRef(false)
  const request = useRef(null)
  useEffect(() => () => request.current?.abort(), [])

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    setEmailConflict(false)
    let validationError = ''
    if (!firstName.trim() || !lastName.trim() || Array.from(firstName.trim()).length > 100 || Array.from(lastName.trim()).length > 100) {
      validationError = 'יש להזין שם פרטי ושם משפחה, עד 100 תווים בכל שדה'
    } else if (!/^[0-9]{9}$/.test(nationalId)) {
      validationError = 'יש להזין תעודת זהות בת 9 ספרות'
    } else if (Array.from(email.trim()).length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      validationError = 'יש להזין כתובת אימייל תקינה'
    } else if (!validPassword(password)) {
      validationError = PASSWORD_HINT
    }
    if (validationError) {
      setError(validationError)
      return
    }
    const controller = new AbortController()
    request.current = controller
    submitting.current = true
    setPending(true)
    setError('')
    try {
      const notice = await register(SERVICES.core, firstName, lastName, nationalId, email, password, fetch, controller.signal)
      if (controller.signal.aborted) return
      setPassword('')
      onRegistered(notice)
    } catch (failure) {
      if (controller.signal.aborted) return
      setPassword('')
      setError(failure.message)
      setEmailConflict(failure instanceof EmailAlreadyRegisteredError)
    } finally {
      submitting.current = false
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <main style={{ fontFamily: 'Arial, sans-serif', maxWidth: 480, margin: '40px auto', padding: 16 }}>
    <h1>הרשמה למערכת</h1>
    <form onSubmit={submit} aria-busy={pending} noValidate>
      <fieldset disabled={pending} style={{ display: 'grid', gap: 12 }}>
        <legend>פרטי הרשמה</legend>
        <label htmlFor="first-name">שם פרטי</label>
        <input id="first-name" name="first_name" autoComplete="given-name" required maxLength={100}
          value={firstName} onChange={e => setFirstName(e.target.value)} />
        <label htmlFor="last-name">שם משפחה</label>
        <input id="last-name" name="last_name" autoComplete="family-name" required maxLength={100}
          value={lastName} onChange={e => setLastName(e.target.value)} />
        <label htmlFor="national-id">תעודת זהות (9 ספרות)</label>
        <input id="national-id" name="national_id" inputMode="numeric" dir="ltr" required pattern="[0-9]{9}" maxLength={9}
          value={nationalId} onChange={e => setNationalId(e.target.value)} />
        <label htmlFor="register-email">אימייל</label>
        <input id="register-email" name="email" type="email" dir="ltr" autoComplete="email" required maxLength={254}
          aria-invalid={emailConflict || undefined} aria-describedby={emailConflict ? 'registration-error' : undefined}
          value={email} onChange={e => {
            setEmail(e.target.value)
            if (emailConflict) {
              setEmailConflict(false)
              setError('')
            }
          }} />
        <label htmlFor="register-password">סיסמה</label>
        <input id="register-password" name="password" type="password" autoComplete="new-password" required
          aria-describedby="password-hint" value={password} onChange={e => setPassword(e.target.value)} />
        <small id="password-hint">{PASSWORD_HINT}</small>
        <button type="submit" disabled={pending}>
          {pending ? 'שולח בקשת הרשמה…' : 'הרשמה'}
        </button>
      </fieldset>
      {error && <p id="registration-error" role="alert" style={{ color: 'crimson' }}>{error}</p>}
    </form>
  </main>
}
