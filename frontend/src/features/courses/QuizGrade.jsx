import { useEffect, useState } from 'react'
import ErrorBoundary from './ErrorBoundary.jsx'
import { getMyGrade } from './quizTakingApi.js'
import { formatTime } from './quizWindow.js'

// AB#281: a crash in this screen shows a message instead of a blank page.
export default function QuizGrade(props) {
  return <ErrorBoundary><Grade {...props} /></ErrorBoundary>
}

// US 68: the student's own grade, only after the results were published.
function Grade({ session, courseId, quiz: { id: quizId, title }, onBack }) {
  const accessToken = session?.access_token
  const [grade, setGrade] = useState(null) // lives only in this screen, and is cleared when it closes
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true // an answer that arrives after the quiz or the user changed is ignored
    setGrade(null)
    setError('')
    getMyGrade(courseId, quizId, accessToken)
      .then(result => active && setGrade(result))
      .catch(requestError => active && setError(
        requestError.detail === 'No submitted quiz' ? 'לא הגשת את הבוחן הזה, ולכן אין לו ציון.' : requestError.message,
      ))
    return () => { active = false }
  }, [courseId, quizId, accessToken, attempt])

  return (
    <section dir="rtl" aria-label={`הציון של ${title}`}>
      <h3>הציון של {title}</h3>
      {!grade && !error && <p role="status">טוען ציון…</p>}
      {error && (
        <>
          <p role="alert">{error}</p>
          <button type="button" onClick={() => setAttempt(count => count + 1)}>ניסיון חוזר</button>{' '}
        </>
      )}
      {grade && !grade.results_published && <p role="status">התוצאות טרם פורסמו.</p>}
      {grade?.results_published && (
        <div role="status">
          <p><strong>ציון: {grade.score} מתוך {grade.max_score} נקודות</strong></p>
          <p>מועד ההגשה: {formatTime(grade.submitted_at)}</p>
        </div>
      )}
      <button type="button" onClick={onBack}>חזרה לרשימת הבחנים</button>
    </section>
  )
}
