import { useEffect, useState } from 'react'
import { SERVICES } from '../../api.js'

const pageSize = 25
// Task 155: new feedback appears without reloading the page.
const refreshMs = 30_000

// Task 153: suggestions of one submission together, organized by assignment section.
function groupBySubmission(rows) {
  const submissions = new Map()
  for (const row of rows) {
    const key = JSON.stringify([row.assignment_id, row.submission_id])
    if (!submissions.has(key)) {
      submissions.set(key, {
        key,
        assignmentId: row.assignment_id,
        submissionId: row.submission_id,
        sections: new Map(),
      })
    }
    const { sections } = submissions.get(key)
    const title = row.section?.trim() || 'הערות כלליות'
    if (!sections.has(title)) sections.set(title, [])
    sections.get(title).push(row)
  }
  return [...submissions.values()]
}

export default function StudentSuggestions({ session, onSessionExpired }) {
  const [page, setPage] = useState(0)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState(null)
  const token = session.access_token
  const visible = result?.page === page && result.retry === retry ? result : null

  useEffect(() => {
    const controller = new AbortController()
    let loading = false
    async function load() {
      if (loading) return
      loading = true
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
        // A failed refresh keeps the feedback already on screen.
        if (!controller.signal.aborted) setResult(previous =>
          previous?.page === page && previous.retry === retry && previous.rows
            ? { ...previous, stale: true }
            : { page, retry, failed: true })
      } finally {
        loading = false
      }
    }
    const refresh = () => { if (document.visibilityState === 'visible') load() }
    load()
    const timer = setInterval(refresh, refreshMs)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
      controller.abort()
    }
  }, [page, retry, token, onSessionExpired])

  return <main className="content-page ai-study-page">
    <h1>משוב על המטלות שלי</h1>
    {!visible && <p role="status">טוען משוב…</p>}
    {visible?.failed && <>
      <p role="alert">לא ניתן לטעון את המשוב כרגע.</p>
      <button onClick={() => setRetry(retry + 1)}>ניסיון חוזר</button>
    </>}
    {visible?.stale && <p role="alert">לא ניתן לרענן את המשוב כרגע. מוצג המידע האחרון שנטען.</p>}
    {visible?.rows?.length === 0 && (page === 0
      ? <p role="status" className="status-panel status-panel--empty">טרם פורסם משוב להצגה. הצעות לשיפור יופיעו כאן לאחר אישור המתרגל.</p>
      : <p role="status" className="status-panel status-panel--empty">אין הצעות נוספות.</p>)}
    {groupBySubmission(visible?.rows?.slice(0, pageSize) ?? []).map(group => <section key={group.key} className="content-card ai-result">
      <h2>מטלה {group.assignmentId} · הגשה {group.submissionId}</h2>
      {[...group.sections].map(([title, items]) => <article key={title} className="ai-feedback-category">
        <h3>{title}</h3>
        <ul>
          {items.map(item => <li key={item.id} className="ai-result-text">
            {item.suggestion_text}
          </li>)}
        </ul>
      </article>)}
    </section>)}
    {page > 0 && <button onClick={() => setPage(page - 1)}>העמוד הקודם</button>}{' '}
    {visible?.rows?.length > pageSize && <button onClick={() => setPage(page + 1)}>העמוד הבא</button>}
  </main>
}
