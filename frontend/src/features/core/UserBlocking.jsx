// Story 82, AB#209: admin finds a user and blocks or unblocks her.
// Blocking takes effect on the user's next request and signs her out (AB#215).
import { useState } from 'react'
import { searchUsers, setBlocked, SessionEndedError } from './adminApi.js'

const ROLES = { student: 'סטודנט/ית', lecturer: 'מרצה', teaching_assistant: 'מתרגל/ת', admin: 'מנהל/ת מערכת' }
const cell = { border: '1px solid #ddd', padding: '4px 8px', textAlign: 'right' }

export default function UserBlocking({ session, onSessionExpired }) {
  const [query, setQuery] = useState('')
  const [users, setUsers] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')

  function failed(err) {
    if (err instanceof SessionEndedError) { onSessionExpired?.(); return }
    setError(String(err.message || err))
  }

  async function search(e) {
    e.preventDefault()
    setError(''); setMessage('')
    try { setUsers((await searchUsers(session, query.trim())).users) } catch (err) { failed(err) }
  }

  async function toggle(user) {
    const block = user.status !== 'blocked'
    const name = `${user.first_name} ${user.last_name}`
    if (!window.confirm(block ? `לחסום את ${name}? היא תנותק מיד ולא תוכל להתחבר.` : `לשחרר את החסימה של ${name}?`)) return
    setBusy(user.id); setError(''); setMessage('')
    try {
      const result = await setBlocked(session, user.id, block)
      setUsers(list => list.map(u => (u.id === user.id ? result.user : u)))
      setMessage(block ? `${name} נחסמה.${result.sessions_revoked ? ' כל ההתחברויות שלה נותקו.' : ''}` : `החסימה של ${name} שוחררה.`)
    } catch (err) { failed(err) } finally { setBusy('') }
  }

  return (
    <section>
      <h2>חסימת משתמשים</h2>
      <form onSubmit={search}>
        <label htmlFor="user-search">חיפוש לפי שם, מייל או ת"ז </label>
        <input id="user-search" value={query} onChange={e => setQuery(e.target.value)} minLength={2} required />{' '}
        <button disabled={query.trim().length < 2}>חיפוש</button>
      </form>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {users && (users.length === 0 ? <p>לא נמצאו משתמשים.</p> : (
        <table style={{ borderCollapse: 'collapse', width: '100%', marginTop: 12 }}>
          <thead><tr>{['שם', 'מייל', 'ת"ז', 'תפקיד', 'מצב', ''].map(h => <th key={h} style={cell}>{h}</th>)}</tr></thead>
          <tbody>
            {users.map(u => (
              <tr key={u.id} style={{ background: u.status === 'blocked' ? '#fde7e9' : undefined }}>
                <td style={cell}>{u.first_name} {u.last_name}</td><td style={cell} dir="ltr">{u.email}</td>
                <td style={cell}>{u.national_id}</td><td style={cell}>{ROLES[u.role] || u.role}</td>
                <td style={cell}>{u.status === 'blocked' ? 'חסום' : 'פעיל'}</td>
                <td style={cell}>
                  {u.role !== 'admin' && u.id !== session.user.id && (
                    <button onClick={() => toggle(u)} disabled={busy === u.id}>
                      {u.status === 'blocked' ? 'שחרור חסימה' : 'חסימה'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </section>
  )
}
