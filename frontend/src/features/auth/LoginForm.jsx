import { useEffect, useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import { login, requireSession } from './login.js'
import { PENDING_2FA } from './twoFactor.js'
import OtpPrompt from './OtpPrompt.jsx'

export default function LoginForm({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [challenge, setChallenge] = useState(null)
  const [pending, setPending] = useState(false)
  const submitting = useRef(false)
  const request = useRef(null)
  useEffect(() => () => request.current?.abort(), [])

  async function submit(event) {
    event.preventDefault()
    if (submitting.current || !username.trim() || !password) return
    const controller = new AbortController()
    request.current = controller
    submitting.current = true
    setPending(true)
    setError('')
    try {
      const session = await login(SERVICES.core, username, password, fetch, controller.signal)
      if (controller.signal.aborted) return
      setPassword('')
      if (session.status === PENDING_2FA) setChallenge(session)
      else onLogin(session)
    } catch (failure) {
      if (controller.signal.aborted) return
      setPassword('')
      setError(failure.message)
    } finally {
      submitting.current = false
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <main style={{ fontFamily: 'Arial, sans-serif', maxWidth: 480, margin: '40px auto', padding: 16 }}>
    <h1>התחברות למערכת</h1>
    {challenge ? <OtpPrompt baseUrl={SERVICES.core} purpose="login" challenge={challenge}
      onCancel={() => setChallenge(null)}
      onVerified={value => {
        const session = requireSession(value)
        setChallenge(null)
        onLogin(session)
      }} /> : <form onSubmit={submit} aria-busy={pending}>
      <fieldset disabled={pending} style={{ display: 'grid', gap: 12 }}>
        <legend>פרטי התחברות</legend>
        <label htmlFor="username">שם משתמש</label>
        <input id="username" name="username" autoComplete="username" required
          value={username} onChange={e => setUsername(e.target.value)} />
        <label htmlFor="password">סיסמה</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required
          value={password} onChange={e => setPassword(e.target.value)} />
        <button disabled={!username.trim() || !password} type="submit">{pending ? 'מתחבר…' : 'התחבר'}</button>
      </fieldset>
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
    </form>}
  </main>
}
