import { useEffect, useRef, useState } from 'react'
import { getPublishedQuizzes } from './quizzesApi.js'
import { getMyGrade } from './quizTakingApi.js'
import { formatTime, STATUS_TEXT } from './quizWindow.js'

const REFRESH_MS = 30000

// US 66: the published quizzes of the course. A quiz can be started only while the server says that it
// is open. The list refreshes itself, so the button follows the window also without reloading the page.
export default function StudentQuizzes({ courseId, accessToken, onStart, onShowGrade }) {
  const [quizzes, setQuizzes] = useState(null) // null until the list arrives
  const [error, setError] = useState('')
  const [startError, setStartError] = useState('')
  const [starting, setStarting] = useState('')
  const [submitted, setSubmitted] = useState([]) // IDs of the quizzes that this student submitted
  const checked = useRef(new Set()) // quizzes that the server already answered about
  const active = useRef(true)

  // The list does not say which quizzes were submitted, but the server has a grade answer only for a
  // submitted quiz. When the check fails the usual button stays, and the next refresh checks again.
  async function findSubmitted(list) {
    const unknown = list.filter(quiz => quiz.status !== 'upcoming' && !checked.current.has(quiz.id))
    await Promise.all(unknown.map(async ({ id }) => {
      try {
        await getMyGrade(courseId, id, accessToken)
        checked.current.add(id)
        if (active.current) setSubmitted(current => [...new Set([...current, id])])
      } catch (requestError) {
        if (requestError.detail === 'No submitted quiz') checked.current.add(id)
      }
    }))
  }

  async function load({ quiet = false } = {}) {
    if (!quiet) setError('')
    try {
      const result = await getPublishedQuizzes(courseId, accessToken)
      if (active.current) {
        setQuizzes(result)
        setError('')
        findSubmitted(result)
      }
      return result
    } catch (requestError) {
      if (active.current && !quiet) setError(requestError.message)
      return null
    }
  }

  useEffect(() => {
    active.current = true
    load()
    const timer = setInterval(() => load({ quiet: true }), REFRESH_MS)
    return () => {
      active.current = false
      clearInterval(timer)
    }
  }, [courseId, accessToken])

  // The window may have closed since the list was loaded, so the server is asked again.
  async function start(quiz) {
    setStarting(quiz.id)
    setStartError('')
    const latest = await load({ quiet: true })
    if (!active.current) return
    setStarting('')
    const now = latest?.find(item => item.id === quiz.id)
    if (now?.status === 'open') onStart(now)
    else if (latest) setStartError(`אי אפשר להתחיל את "${quiz.title}": הבוחן כבר לא פתוח.`)
    else setStartError('לא ניתן לבדוק אם הבוחן פתוח. נסו שוב.')
  }

  return (
    <>
      <h3>הבחנים בקורס</h3>
      {!quizzes && !error && <p role="status">טוען בחנים…</p>}
      {error && (
        <>
          <p role="alert" style={{ color: 'crimson' }}>{error}</p>
          <button type="button" onClick={() => load()}>ניסיון חוזר</button>
        </>
      )}
      {startError && <p role="alert">{startError}</p>}
      {quizzes?.length === 0 && <p>עדיין לא פורסמו בחנים בקורס זה.</p>}
      {quizzes?.length > 0 && (
        <ul>
          {quizzes.map(quiz => (
            <li key={quiz.id}>
              <h4>{quiz.title}</h4>
              <p>
                {STATUS_TEXT[quiz.status]}. פתיחה: {formatTime(quiz.opens_at)}, סגירה: {formatTime(quiz.closes_at)}
              </p>
              {submitted.includes(quiz.id) ? (
                <button type="button" aria-label={`צפייה בהגשה של ${quiz.title}`} onClick={() => onStart(quiz)}>
                  צפייה בהגשה
                </button>
              ) : (
                <button
                  type="button"
                  disabled={quiz.status !== 'open' || Boolean(starting)}
                  aria-label={`התחלת ${quiz.title}`}
                  onClick={() => start(quiz)}
                >
                  התחלת הבוחן
                </button>
              )}{' '}
              {quiz.status !== 'upcoming' && (
                <button type="button" aria-label={`הציון שלי ב${quiz.title}`} onClick={() => onShowGrade(quiz)}>
                  הציון שלי
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
