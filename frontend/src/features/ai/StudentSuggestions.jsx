import { useEffect, useState } from 'react'
import { SERVICES } from '../../api.js'

const pageSize = 25

export default function StudentSuggestions({ session, onSessionExpired }) {
  const [page, setPage] = useState(0)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState(null)
  const token = session.access_token
  const visible = result?.page === page && result.retry === retry ? result : null

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch(
          `${SERVICES.ai}/api/ai/suggestions?limit=${pageSize + 1}&offset=${page * pageSize}`, {
            cache: 'no-store',
            headers: { Authorization: `Bearer ${token}` },
            signal: controller.signal,
          },
        )
        if (controller.signal.aborted) return
        if (response.status === 401) return onSessionExpired()
        if (!response.ok) throw new Error('Feedback unavailable')
        const rows = await response.json()
        if (!Array.isArray(rows)) throw new Error('Invalid feedback response')
        if (!controller.signal.aborted) setResult({ page, retry, rows })
      } catch {
        if (!controller.signal.aborted) setResult({ page, retry, failed: true })
      }
    }
    load()
    return () => controller.abort()
  }, [page, retry, token, onSessionExpired])

  return <main>
    <h1>משוב על המטלות שלי</h1>
    {!visible && <p role="status">טוען משוב…</p>}
    {visible?.failed && <>
      <p role="alert">לא ניתן לטעון את המשוב כרגע.</p>
      <button onClick={() => setRetry(retry + 1)}>ניסיון חוזר</button>
    </>}
    {visible?.rows?.length === 0 && <p>טרם פורסם משוב להצגה.</p>}
    {visible?.rows?.slice(0, pageSize).map(item => <article key={item.id}>
      <h2>{item.section || 'הצעה לשיפור'}</h2>
      <p>מטלה {item.assignment_id} · הגשה {item.submission_id}</p>
      <p style={{ whiteSpace: 'pre-wrap' }}>{item.suggestion_text}</p>
    </article>)}
    {page > 0 && <button onClick={() => setPage(page - 1)}>העמוד הקודם</button>}{' '}
    {visible?.rows?.length > pageSize && <button onClick={() => setPage(page + 1)}>העמוד הבא</button>}
  </main>
}
