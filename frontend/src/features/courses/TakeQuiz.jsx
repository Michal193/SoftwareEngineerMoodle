import { useEffect, useRef, useState } from 'react'
import ErrorBoundary from './ErrorBoundary.jsx'
import { isAlreadySubmitted, isClosed, saveAnswers, submitQuiz, takeQuiz } from './quizTakingApi.js'
import { formatTime } from './quizWindow.js'

const AUTO_SAVE_MS = 10000
const SAVE_TEXT = {
  saving: 'שומר…',
  saved: 'כל התשובות נשמרו.',
  waiting: 'יש שינויים שעוד לא נשמרו. הם יישמרו תוך 10 שניות.',
  retry: 'השמירה לא הצליחה. ננסה שוב בעוד 10 שניות, ואפשר להמשיך לענות.',
}

// AB#281: a crash in this screen shows a message instead of a blank page.
export default function TakeQuiz(props) {
  return <ErrorBoundary><QuizForm {...props} /></ErrorBoundary>
}

// US 67: answer a quiz. The answers are saved every 10 seconds, and after submitting nothing can change.
function QuizForm({ session, courseId, quiz: { id: quizId, title }, onBack }) {
  const accessToken = session?.access_token
  const [quiz, setQuiz] = useState(null) // null until the questions arrive
  const [answers, setAnswers] = useState({})
  const [saveState, setSaveState] = useState('')
  const [closed, setClosed] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const latest = useRef({}) // all the answers on the screen
  const unsaved = useRef({}) // only what the server did not confirm yet
  const saving = useRef(null) // the save that is running now, so two saves never overlap
  const editable = useRef(false)
  const active = useRef(true)

  const submitted = quiz?.status === 'submitted'
  const answeredCount = Object.keys(answers).length

  function show(loaded) {
    editable.current = loaded.status !== 'submitted'
    // Answers that are not saved yet are newer than the ones on the server.
    if (!editable.current) unsaved.current = {}
    latest.current = { ...loaded.answers, ...unsaved.current }
    setAnswers(latest.current)
    setQuiz(loaded)
  }

  async function load() {
    setError('')
    try {
      const loaded = await takeQuiz(courseId, quizId, accessToken)
      if (active.current) show(loaded)
      return loaded
    } catch (requestError) {
      if (!active.current) return null
      if (isClosed(requestError)) close()
      else setError(requestError.message)
      return null
    }
  }

  function close() {
    editable.current = false
    unsaved.current = {}
    setClosed(true)
    setConfirming(false)
    setSaveState('')
  }

  // Sends what changed since the last save. A failed save stays in `unsaved` and is sent again.
  function save() {
    if (saving.current || !editable.current || !Object.keys(unsaved.current).length) return saving.current
    const sent = { ...unsaved.current }
    setSaveState('saving')
    saving.current = saveAnswers(courseId, quizId, sent, accessToken)
      .then(() => {
        for (const [question, option] of Object.entries(sent)) {
          if (unsaved.current[question] === option) delete unsaved.current[question]
        }
        if (active.current && editable.current) {
          setSaveState(Object.keys(unsaved.current).length ? 'waiting' : 'saved')
        }
      })
      .catch(requestError => {
        if (!active.current || !editable.current) return
        if (isClosed(requestError)) close()
        else if (isAlreadySubmitted(requestError)) load() // submitted in another tab
        else if (requestError.status === 401) {
          setSaveState('')
          setError(requestError.message)
        } else setSaveState('retry')
      })
      .finally(() => { saving.current = null })
    return saving.current
  }

  // Leaving the screen does not lose the last answers, also when an earlier save is still running.
  function saveBeforeLeaving() {
    const running = saving.current
    if (!running || !editable.current) return save()
    return running.then(() => {
      if (Object.keys(unsaved.current).length) {
        return saveAnswers(courseId, quizId, unsaved.current, accessToken).catch(() => {})
      }
    })
  }

  useEffect(() => {
    active.current = true
    load()
    const timer = setInterval(save, AUTO_SAVE_MS)
    const warn = event => { if (Object.keys(unsaved.current).length) event.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => {
      clearInterval(timer)
      window.removeEventListener('beforeunload', warn)
      saveBeforeLeaving()
      active.current = false
      editable.current = false
    }
  }, [courseId, quizId, accessToken])

  function choose(questionId, optionId) {
    latest.current = { ...latest.current, [questionId]: optionId }
    unsaved.current[questionId] = optionId
    setAnswers(latest.current)
    setSaveState(current => (current === 'retry' || current === 'saving' ? current : 'waiting'))
  }

  async function submit() {
    setSubmitting(true)
    setError('')
    await saving.current
    try {
      if (!editable.current) return // the save found that the quiz is closed or submitted
      const receipt = await submitQuiz(courseId, quizId, latest.current, accessToken)
      if (active.current) show({ ...quiz, answers: latest.current, status: 'submitted', submitted_at: receipt.submitted_at })
    } catch (requestError) {
      if (!active.current) return
      if (isClosed(requestError)) close()
      else {
        // The answer may have been lost after the quiz was submitted, so the server is asked.
        const now = isAlreadySubmitted(requestError) || requestError.status === 0 || requestError.status >= 500
          ? await load() : null
        if (active.current && now?.status !== 'submitted') setError(`הבוחן לא הוגש. ${requestError.message}`)
      }
    } finally {
      if (active.current) {
        setSubmitting(false)
        setConfirming(false)
      }
    }
  }

  return (
    <section dir="rtl" aria-label={`מענה על ${title}`}>
      <h3>{title}</h3>
      {!quiz && !error && !closed && <p role="status">טוען שאלות…</p>}
      {closed && (
        <p role="alert">הבוחן נסגר ולא ניתן לענות עליו. תשובות שנשמרו לפני הסגירה נשארו שמורות, אבל הבוחן לא הוגש.</p>
      )}
      {submitted && (
        <section role="status" aria-label="אישור הגשה">
          <h4>הבוחן הוגש בהצלחה</h4>
          <p>
            מועד ההגשה: {formatTime(quiz.submitted_at)}. נענו {answeredCount} מתוך {quiz.questions.length} שאלות.
            לא ניתן לשנות את התשובות.
          </p>
        </section>
      )}
      {quiz && !submitted && !closed && (
        <p>הבוחן ייסגר ב-{formatTime(quiz.closes_at)}. יש להגיש אותו לפני כן.</p>
      )}

      {quiz && quiz.questions.map((question, index) => (
        <fieldset key={question.id} disabled={submitted || closed || confirming}>
          <legend>{index + 1}. {question.question_text}</legend>
          {question.options.map(option => (
            <div key={option.id}>
              <label>
                <input
                  type="radio"
                  name={question.id}
                  checked={answers[question.id] === option.id}
                  onChange={() => choose(question.id, option.id)}
                />{' '}
                {option.option_text}
              </label>
            </div>
          ))}
        </fieldset>
      ))}

      {!submitted && !closed && saveState && <p role="status">{SAVE_TEXT[saveState]}</p>}
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {error && !quiz && <button type="button" onClick={load}>ניסיון חוזר</button>}

      {quiz && !submitted && !closed && !confirming && (
        <button type="button" onClick={() => setConfirming(true)}>הגשת הבוחן</button>
      )}
      {confirming && (
        <ConfirmSubmit
          answered={answeredCount}
          total={quiz.questions.length}
          busy={submitting}
          onConfirm={submit}
          onCancel={() => setConfirming(false)}
        />
      )}{' '}
      <button type="button" onClick={onBack} disabled={submitting}>חזרה לרשימת הבחנים</button>
    </section>
  )
}

function ConfirmSubmit({ answered, total, busy, onConfirm, onCancel }) {
  const cancel = useRef(null)
  useEffect(() => { cancel.current?.focus() }, [])

  return (
    <div
      role="alertdialog"
      aria-labelledby="confirm-submit-title"
      aria-describedby="confirm-submit-text"
      onKeyDown={event => { if (event.key === 'Escape' && !busy) onCancel() }}
      style={{ border: '2px solid #1a56db', borderRadius: 8, padding: 16, marginBlock: 16 }}
    >
      <h4 id="confirm-submit-title">להגיש את הבוחן?</h4>
      <p id="confirm-submit-text">
        ענית על {answered} מתוך {total} שאלות.
        {answered < total && ' שאלות בלי תשובה לא יקבלו ניקוד.'} אחרי ההגשה לא ניתן לשנות את התשובות.
      </p>
      <button type="button" onClick={onConfirm} disabled={busy}>{busy ? 'מגיש…' : 'כן, להגיש'}</button>{' '}
      <button type="button" ref={cancel} onClick={onCancel} disabled={busy}>ביטול</button>
    </div>
  )
}
