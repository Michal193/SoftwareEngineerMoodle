// Story 82, AB#209: admin finds a user and blocks or unblocks her.
// Blocking takes effect on the user's next request and signs her out (AB#215).
import { useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import { searchUsers, setBlocked, SessionEndedError } from './adminApi.js'

const ROLES = { student: 'סטודנט/ית', lecturer: 'מרצה', teaching_assistant: 'מתרגל/ת', admin: 'מנהל/ת מערכת' }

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
    <section className="content-page">
      <h2>חסימת משתמשים</h2>
      <form onSubmit={search} className="content-card action-row">
        <label htmlFor="user-search">חיפוש לפי שם, מייל או ת"ז </label>
        <input id="user-search" value={query} onChange={e => setQuery(e.target.value)} minLength={2} required />{' '}
        <button disabled={query.trim().length < 2}>חיפוש</button>
      </form>
      {message && <StatusMessage tone="success">{message}</StatusMessage>}
      {error && <StatusMessage tone="error">{error}</StatusMessage>}
      {users && (users.length === 0 ? <StatusMessage tone="empty">לא נמצאו משתמשים.</StatusMessage> : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="תוצאות חיפוש משתמשים">
          <table className="data-table">
            <thead><tr>{['שם', 'מייל', 'ת"ז', 'תפקיד', 'מצב', ''].map(h => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>
              {users.map(u => (
                <tr key={u.id} data-status={u.status}>
                  <td>{u.first_name} {u.last_name}</td><td dir="ltr">{u.email}</td>
                  <td>{u.national_id}</td><td>{ROLES[u.role] || u.role}</td>
                  <td>{u.status === 'blocked' ? 'חסום' : 'פעיל'}</td>
                  <td>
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
        </div>
      ))}
    </section>
  )
}
