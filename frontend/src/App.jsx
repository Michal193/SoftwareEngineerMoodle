import { useEffect, useState } from 'react'
import { SERVICES } from './api.js'
import NotificationSettingsPage from './features/analytics/NotificationSettingsPage.jsx'
import AISummary from './features/ai/AISummary.jsx'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

const navBarStyle = {
  backgroundColor: '#0f172a',
  color: '#ffffff',
  padding: '12px 24px',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 16,
  fontFamily: 'system-ui, -apple-system, Arial, sans-serif',
}

const navLinksStyle = {
  display: 'flex',
  gap: 12,
  alignItems: 'center',
}

function navLinkStyle(active) {
  return {
    color: active ? '#ffffff' : '#cbd5e1',
    backgroundColor: active ? '#2563eb' : 'transparent',
    textDecoration: 'none',
    padding: '8px 14px',
    borderRadius: 6,
    fontSize: '0.92rem',
    fontWeight: active ? 600 : 500,
  }
}

function InfraCheckPage() {
  const [status, setStatus] = useState({})
  const [message, setMessage] = useState('')
  const [author, setAuthor] = useState('')
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    Object.entries(SERVICES).forEach(([name, url]) => {
      fetch(`${url}/health`)
        .then(r => r.json())
        .then(() => setStatus(s => ({ ...s, [name]: 'עובד' })))
        .catch(() => setStatus(s => ({ ...s, [name]: 'לא עונה' })))
    })
    load()
  }, [])

  async function load() {
    try {
      const r = await fetch(`${SERVICES.core}/api/core/infra-check`)
      const data = await r.json()
      if (!r.ok) throw new Error(data.detail)
      setRows(data)
      setError('')
    } catch (e) {
      setError(String(e.message || e))
    }
  }

  async function send(e) {
    e.preventDefault()
    const r = await fetch(`${SERVICES.core}/api/core/infra-check`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, author: author || 'anonymous' }),
    })
    const data = await r.json()
    if (!r.ok) {
      setError(data.detail)
      return
    }
    setMessage('')
    load()
  }

  return (
    <main style={{ fontFamily: 'Arial, sans-serif', maxWidth: 720, margin: '40px auto', padding: 16 }}>
      <h1>בדיקת תשתית – Moodle</h1>
      <section style={box}>
        <h2>מצב השירותים</h2>
        <ul>
          {Object.keys(SERVICES).map(n => (
            <li key={n}>
              backend-{n}: {status[n] || 'בודק…'}
            </li>
          ))}
        </ul>
      </section>
      <section style={box}>
        <h2>Frontend → Backend → Supabase</h2>
        <form onSubmit={send}>
          <input placeholder="שם" value={author} onChange={e => setAuthor(e.target.value)} />{' '}
          <input
            placeholder="הודעה"
            value={message}
            onChange={e => setMessage(e.target.value)}
            required
          />{' '}
          <button>שמירה ב-Supabase</button>
        </form>
        {error && <p style={{ color: 'crimson' }}>שגיאה: {error}</p>}
        <ul>
          {rows.map(r => (
            <li key={r.id}>
              {r.author}: {r.message} ({new Date(r.created_at).toLocaleString('he-IL')})
            </li>
          ))}
        </ul>
      </section>
      <p>כל קבוצה מוסיפה את המסכים שלה בתיקייה src/features/&lt;תחום&gt;.</p>
       <AISummary />
    </main>
  )
}

export default function App() {
  const [pathname, setPathname] = useState(() => window.location.pathname || '/')

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname || '/')
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  function navigate(e, path) {
    e.preventDefault()
    if (pathname === path) return
    window.history.pushState({}, '', path)
    setPathname(path)
  }

  const isNotificationsSettings = pathname === '/settings/notifications'

  return (
    <div style={{ minHeight: '100vh', backgroundColor: '#f8fafc' }}>
      <header style={navBarStyle}>
        <strong style={{ fontSize: '1.05rem' }}>Moodle LMS</strong>
        <nav aria-label="ניווט ראשי" style={navLinksStyle}>
          <a href="/" style={navLinkStyle(!isNotificationsSettings)} onClick={e => navigate(e, '/')}>
            בדיקת תשתית
          </a>
          <a
            href="/settings/notifications"
            style={navLinkStyle(isNotificationsSettings)}
            onClick={e => navigate(e, '/settings/notifications')}
          >
            הגדרות התראות
          </a>
        </nav>
      </header>

      {isNotificationsSettings ? <NotificationSettingsPage /> : <InfraCheckPage />}
    </div>
  )
}
