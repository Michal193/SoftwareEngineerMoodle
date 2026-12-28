import { useEffect, useRef, useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import { SERVICES } from '../../api.js'
import { login } from './login.js'

export default function LoginForm({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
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
      onLogin(session)
    } catch (failure) {
      if (controller.signal.aborted) return
      setPassword('')
      setError(failure.message)
    } finally {
      submitting.current = false
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <main className="auth-form">
    <h1>כניסה לאתר</h1>
    <form onSubmit={submit} aria-busy={pending}>
      <fieldset disabled={pending} className="field-stack">
        <legend className="visually-hidden">פרטי התחברות</legend>
        <label htmlFor="username">שם משתמש</label>
        <input id="username" name="username" autoComplete="username" required
          value={username} onChange={e => setUsername(e.target.value)} />
        <label htmlFor="password">סיסמה</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required
          value={password} onChange={e => setPassword(e.target.value)} />
        <button className="primary-button" disabled={!username.trim() || !password} type="submit">{pending ? 'מתחבר…' : 'התחבר'}</button>
      </fieldset>
      {pending && <StatusMessage>בודק את פרטי ההתחברות…</StatusMessage>}
      {error && <StatusMessage tone="error">{error}</StatusMessage>}
    </form>
  </main>
}
