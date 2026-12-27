// AB#219: the screen the reset link opens. Also used by imported users (invite link)
// to choose their first password. The link token is used once and never stored.
import { useState } from 'react'
import { completeReset, validPassword, PASSWORD_HINT } from './passwordReset.js'

const LINK_ERROR = 'הקישור פג תוקף או כבר נוצל. יש לבקש קישור חדש.'

export default function ResetPassword({ redirect, onDone, onRequestNew }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState(redirect?.kind === 'error' ? LINK_ERROR : '')
  const [done, setDone] = useState('')
  const [pending, setPending] = useState(false)
  const title = redirect?.kind === 'invite' ? 'הגדרת סיסמה לחשבון החדש' : 'איפוס סיסמה'
  const linkBroken = redirect?.kind === 'error' || !redirect?.token

  async function submit(e) {
    e.preventDefault()
    if (!validPassword(password)) { setError(PASSWORD_HINT); return }
    if (password !== confirm) { setError('הסיסמאות אינן זהות'); return }
    setPending(true); setError('')
    try {
      setDone(await completeReset(redirect.token, password))
      setPassword(''); setConfirm('')
    } catch (err) {
      setError(err.message)
    } finally { setPending(false) }
  }

  return <main style={{ fontFamily: 'Arial, sans-serif', maxWidth: 480, margin: '40px auto', padding: 16 }}>
    <h1>{title}</h1>
    {done ? <>
      <p role="status">{done}</p>
      <button onClick={onDone}>להתחברות</button>
    </> : linkBroken ? <>
      <p role="alert" style={{ color: 'crimson' }}>{error || LINK_ERROR}</p>
      <button onClick={onRequestNew}>בקשת קישור חדש</button>
    </> : <form onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
      <label htmlFor="new-password">סיסמה חדשה</label>
      <input id="new-password" type="password" autoComplete="new-password" required
        value={password} onChange={e => setPassword(e.target.value)} disabled={pending} />
      <small>{PASSWORD_HINT}</small>
      <label htmlFor="confirm-password">אימות סיסמה</label>
      <input id="confirm-password" type="password" autoComplete="new-password" required
        value={confirm} onChange={e => setConfirm(e.target.value)} disabled={pending} />
      <button disabled={pending || !password || !confirm}>{pending ? 'שומר…' : 'שמירת הסיסמה'}</button>
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
    </form>}
  </main>
}
