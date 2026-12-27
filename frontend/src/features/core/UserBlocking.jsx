// AB#209, AB#256: admin finds a user and marks the account active or inactive.
// Deactivation takes effect on the user's next request and signs the user out (AB#215).
import { useRef, useState } from 'react'
import ConfirmDialog from './ConfirmDialog.jsx'
import { searchUsers, setStatus, SessionEndedError } from './adminApi.js'

const ROLES = { student: 'סטודנט/ית', lecturer: 'מרצה', teaching_assistant: 'מתרגל/ת', admin: 'מנהל/ת מערכת' }
const cell = { border: '1px solid #ddd', padding: '4px 8px', textAlign: 'right' }
const badge = { borderRadius: 12, padding: '2px 10px', whiteSpace: 'nowrap' }
const STATUS_LABEL = { active: 'פעיל', inactive: 'לא פעיל' }
const STATUS_COLORS = { active: { background: '#dff3e4', color: '#14532d' }, inactive: { background: '#fde7e9', color: '#8a1020' } }

// Only 'active' gives access, so any other value (like the older 'blocked') is shown as inactive.
const statusOf = user => (user.status === 'active' ? 'active' : 'inactive')
const nameOf = user => `${user.first_name} ${user.last_name}`

export default function UserBlocking({ session, onSessionExpired }) {
  const [query, setQuery] = useState('')
  const [users, setUsers] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null) // the user in the open confirmation window
  const [busy, setBusy] = useState(false)
  const saving = useRef(false) // blocks a second click before React re-renders

  function failed(err) {
    if (err instanceof SessionEndedError) { onSessionExpired?.(); return }
    setError(String(err.message || err))
  }

  async function search(e) {
    e.preventDefault()
    setError(''); setMessage('')
    try { setUsers((await searchUsers(session, query.trim())).users) } catch (err) { failed(err) }
  }

  async function changeStatus() {
    if (saving.current) return
    saving.current = true
    setBusy(true); setError(''); setMessage('')
    const next = statusOf(selected) === 'active' ? 'inactive' : 'active'
    try {
      const result = await setStatus(session, selected.id, next)
      // The table changes only after the server confirmed the save.
      setUsers(list => list.map(u => (u.id === selected.id ? result.user : u)))
      setMessage(`החשבון של ${nameOf(selected)} סומן כ"${STATUS_LABEL[next]}".${result.sessions_revoked ? ' כל ההתחברויות הפתוחות נותקו.' : ''}`)
    } catch (err) { failed(err) } finally {
      saving.current = false
      setBusy(false); setSelected(null)
    }
  }

  function lockReason(user) {
    if (user.id === session.user.id) return 'אי אפשר לשנות את הסטטוס של החשבון שלך'
    if (user.role === 'admin') return 'אי אפשר לשנות סטטוס של מנהל מערכת'
    return ''
  }

  const current = selected && statusOf(selected)
  return (
    <section dir="rtl">
      <h2>חסימת משתמשים</h2>
      <form onSubmit={search}>
        <label htmlFor="user-search">חיפוש לפי שם, מייל או ת"ז </label>
        <input id="user-search" value={query} onChange={e => setQuery(e.target.value)} minLength={2} required />{' '}
        <button disabled={query.trim().length < 2}>חיפוש</button>
      </form>
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {users && (users.length === 0 ? <p>לא נמצאו משתמשים.</p> : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ borderCollapse: 'collapse', width: '100%', marginTop: 12 }}>
            <thead><tr>{['שם', 'מייל', 'ת"ז', 'תפקיד', 'סטטוס', 'פעולה'].map(h => <th key={h} style={cell}>{h}</th>)}</tr></thead>
            <tbody>
              {users.map(u => {
                const status = statusOf(u)
                return (
                  <tr key={u.id}>
                    <td style={cell}>{nameOf(u)}</td><td style={cell} dir="ltr">{u.email}</td>
                    <td style={cell}>{u.national_id}</td><td style={cell}>{ROLES[u.role] || u.role}</td>
                    <td style={cell}><span style={{ ...badge, ...STATUS_COLORS[status] }}>{STATUS_LABEL[status]}</span></td>
                    <td style={cell}>
                      <button type="button" onClick={() => setSelected(u)} disabled={busy || Boolean(lockReason(u))}
                        title={lockReason(u) || undefined}>
                        {status === 'active' ? 'סימון כלא פעיל' : 'סימון כפעיל'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ))}
      {selected && (
        <ConfirmDialog title="שינוי סטטוס חשבון" busy={busy} onConfirm={changeStatus} onCancel={() => setSelected(null)}>
          <p><strong>{nameOf(selected)}</strong> (<bdi>{selected.email}</bdi>)</p>
          <p>{current === 'active' ? 'מ"פעיל" ל"לא פעיל"' : 'מ"לא פעיל" ל"פעיל"'}</p>
          <p>{current === 'active'
            ? 'סימון החשבון כ"לא פעיל" מונע התחברות למערכת באופן מיידי. נתוני המשתמש לא יימחקו.'
            : 'לאחר האישור אפשר יהיה להתחבר שוב לחשבון.'}</p>
        </ConfirmDialog>
      )}
    </section>
  )
}
