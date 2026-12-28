// Task 158: instructor screen to review, edit and approve the AI feedback (US 87).
//   <FeedbackReview accessToken={token} />
// Optional: renderSubmission={feedback => <... />} shows the student's original submission next to
// the draft. No service returns it to the screen yet, so without it a short notice is shown.
// The server checks the role and the data again: the checks here only help the user.
import { useEffect, useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import { approveFeedback, listFeedback, rejectFeedback, saveFeedback } from './feedbackApi.js'

const MAX_TEXT = 5000
const STATUS = { pending: 'ממתין לאישור', approved: 'מאושר', rejected: 'נדחה' }

const field = { display: 'block', width: '100%', boxSizing: 'border-box', padding: 8, marginBottom: 12 }

const toForm = feedback => ({
  text: feedback?.feedback_text ?? '',
  score: feedback?.score == null ? '' : String(feedback.score),
})

// Returns { changes } to send to the server, or { error } when the form cannot be saved.
function readForm(form, feedback, scoreRequired) {
  const text = form.text.trim()
  if (!text) return { error: 'יש לכתוב טקסט משוב.' }
  if (text.length > MAX_TEXT) return { error: `המשוב ארוך מדי (עד ${MAX_TEXT} תווים).` }

  if (form.score.trim() === '') {
    // The API cannot erase a score that already exists.
    if (scoreRequired || feedback.score != null) return { error: 'יש להזין ציון.' }
    return { changes: { feedback_text: text } }
  }
  const score = Number(form.score)
  if (!Number.isFinite(score) || score < 0 || score > 100) {
    return { error: 'הציון חייב להיות מספר בין 0 ל-100.' }
  }
  return { changes: { feedback_text: text, score } }
}

export default function FeedbackReview({ accessToken, renderSubmission }) {
  const [filter, setFilter] = useState('pending')
  const [reload, setReload] = useState(0)
  const [items, setItems] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [form, setForm] = useState(toForm())
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const selected = items.find(item => item.id === selectedId)
  const isFinal = selected?.status === 'approved'
  const isDirty = Boolean(selected) && JSON.stringify(form) !== JSON.stringify(toForm(selected))

  useEffect(() => {
    const controller = new AbortController()
    setIsLoading(true)
    setError('')
    setItems([])
    setSelectedId(null)

    listFeedback(filter, accessToken, controller.signal)
      .then(data => {
        if (!Array.isArray(data)) throw new Error('התקבלו נתונים לא תקינים.')
        setItems(data)
      })
      .catch(e => {
        if (e.name !== 'AbortError') setError(e.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false)
      })

    return () => controller.abort()
  }, [filter, reload, accessToken])

  // Do not lose unsaved edits without asking.
  const mayDiscard = () => !isDirty || window.confirm('יש שינויים שלא נשמרו. להמשיך בלי לשמור?')

  function clearMessages() {
    setError('')
    setNotice('')
    setConfirming(false)
  }

  function select(item) {
    if (item.id === selectedId || !mayDiscard()) return
    clearMessages()
    setSelectedId(item.id)
    setForm(toForm(item))
  }

  function change(name, value) {
    clearMessages()
    setForm(current => ({ ...current, [name]: value }))
  }

  // Replaces the item with what the database returned: the screen never guesses a new status.
  function keep(saved) {
    setItems(current => current.map(item => (item.id === saved.id ? saved : item)))
    setForm(toForm(saved))
  }

  async function run(action) {
    clearMessages()
    setIsSaving(true)
    try {
      await action()
    } catch (e) {
      setError(e.message)
    } finally {
      setIsSaving(false)
    }
  }

  function save() {
    const { changes, error: invalid } = readForm(form, selected, false)
    if (invalid) return setError(invalid)
    run(async () => {
      keep(await saveFeedback(selected.id, changes, accessToken))
      setNotice('השינויים נשמרו. המשוב עדיין לא פורסם לסטודנט.')
    })
  }

  function askApproval() {
    clearMessages()
    const { error: invalid } = readForm(form, selected, true)
    if (invalid) return setError(invalid)
    setConfirming(true)
  }

  function approve() {
    const { changes, error: invalid } = readForm(form, selected, true)
    if (invalid) return setError(invalid)
    run(async () => {
      // Save first, so that what gets published is exactly what is on the screen.
      keep(await saveFeedback(selected.id, changes, accessToken))
      keep(await approveFeedback(selected.id, accessToken))
      setNotice('המשוב אושר.')
    })
  }

  function reject() {
    if (!mayDiscard()) return
    run(async () => {
      keep(await rejectFeedback(selected.id, accessToken))
      setNotice('המשוב נדחה.')
    })
  }

  return (
    <section dir="rtl" style={{ fontFamily: 'Arial, sans-serif' }}>
      <h2>בדיקה ואישור משוב AI</h2>

      <label>
        הצגה:{' '}
        <select
          value={filter}
          disabled={isSaving}
          onChange={e => {
            if (!mayDiscard()) return
            clearMessages()
            setFilter(e.target.value)
          }}
        >
          {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>{' '}
      <button
        type="button"
        disabled={isSaving || isLoading}
        onClick={() => {
          if (!mayDiscard()) return
          clearMessages()
          setReload(n => n + 1)
        }}
      >
        רענון
      </button>

      {isLoading && <StatusMessage>טוען משובים…</StatusMessage>}
      {!isLoading && !error && items.length === 0 && <StatusMessage tone="empty">אין משובים להצגה.</StatusMessage>}

      <ul style={{ listStyle: 'none', padding: 0 }}>
        {items.map(item => (
          <li key={item.id}>
            <button
              type="button"
              aria-pressed={item.id === selectedId}
              disabled={isSaving}
              onClick={() => select(item)}
              style={{ ...field, textAlign: 'right', fontWeight: item.id === selectedId ? 'bold' : 'normal' }}
            >
              מטלה {item.assignment_id} · הגשה {item.submission_id} · {STATUS[item.status] || item.status}
            </button>
          </li>
        ))}
      </ul>

      {selected && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
          <article className="content-card" style={{ flex: '1 1 260px', minWidth: 0 }}>
            <h3>ההגשה המקורית</h3>
            {renderSubmission ? renderSubmission(selected) : <p>תצוגת ההגשה עדיין לא זמינה.</p>}
          </article>

          <form className="content-card" style={{ flex: '2 1 320px', minWidth: 0 }} onSubmit={e => e.preventDefault()}>
            <h3>טיוטת המשוב — {STATUS[selected.status] || selected.status}</h3>
            <label>
              טקסט המשוב
              <textarea
                style={field}
                rows={10}
                maxLength={MAX_TEXT}
                value={form.text}
                readOnly={isFinal || isSaving}
                onChange={e => change('text', e.target.value)}
              />
            </label>
            <label>
              ציון (0–100)
              <input
                style={{ ...field, maxWidth: 140 }}
                type="number"
                min="0"
                max="100"
                step="any"
                value={form.score}
                readOnly={isFinal || isSaving}
                onChange={e => change('score', e.target.value)}
              />
            </label>

            {!isFinal && !confirming && (
              <div className="action-row">
                <button type="button" disabled={isSaving || !isDirty} onClick={save}>שמירת שינויים</button>
                <button type="button" disabled={isSaving} onClick={askApproval}>אישור</button>
                {selected.status === 'pending' && (
                  <button type="button" disabled={isSaving} onClick={reject}>דחייה</button>
                )}
              </div>
            )}
            {confirming && (
              <div role="group" aria-label="אישור פרסום">
                <p>לאחר האישור המשוב והציון יהיו גלויים לסטודנט ולא ניתן יהיה לשנות אותם.</p>
                <button type="button" onClick={approve}>כן, לאשר</button>{' '}
                <button type="button" onClick={() => setConfirming(false)}>ביטול</button>
              </div>
            )}
            {isSaving && <StatusMessage>שומר…</StatusMessage>}
          </form>
        </div>
      )}

      {error && <StatusMessage tone="error">{error}</StatusMessage>}
      {notice && <StatusMessage tone="success">{notice}</StatusMessage>}
    </section>
  )
}
