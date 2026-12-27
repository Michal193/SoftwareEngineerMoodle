// AB#217: "forgot password" - asks Supabase to email a one-time reset link.
import { useState } from 'react'
import { requestReset } from './passwordReset.js'

export default function ForgotPassword({ onBack }) {
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setPending(true); setError(''); setMessage('')
    try { setMessage(await requestReset(email)) } catch (err) { setError(err.message) } finally { setPending(false) }
  }

  return <main style={{ fontFamily: 'Arial, sans-serif', maxWidth: 480, margin: '40px auto', padding: 16 }}>
    <h1>שכחתי סיסמה</h1>
    <p>נשלח קישור חד-פעמי לאיפוס הסיסמה לכתובת המייל שלך.</p>
    <form onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
      <label htmlFor="reset-email">כתובת מייל</label>
      <input id="reset-email" type="email" autoComplete="email" required dir="ltr"
        value={email} onChange={e => setEmail(e.target.value)} disabled={pending} />
      <button disabled={pending || !email.trim()}>{pending ? 'שולח…' : 'שליחת קישור'}</button>
    </form>
    {message && <p role="status">{message}</p>}
    {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
    <button type="button" onClick={onBack}>חזרה להתחברות</button>
  </main>
}
