import { useEffect, useState } from 'react'
import CreateQuizForm from './CreateQuizForm.jsx'
import PublishQuizForm from './PublishQuizForm.jsx'
import PublishResultsButton from './PublishResultsButton.jsx'
import { getQuiz, getQuizzes } from './quizzesApi.js'
import { formatTime, quizStatus, STATUS_TEXT } from './quizWindow.js'

// What the course staff sees: the form, the saved quizzes, and each quiz with its answers.
export default function StaffQuizzes({ courseId, accessToken }) {
  const [quizzes, setQuizzes] = useState(null) // null until the list arrives
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let active = true // an answer for a course that was replaced is ignored
    setError('')
    getQuizzes(courseId, accessToken)
      .then(result => active && setQuizzes(result))
      .catch(requestError => active && setError(requestError.message))
    return () => { active = false }
  }, [courseId, accessToken, reload])

  function showPublished(published) {
    setQuizzes(current => current.map(quiz => (quiz.id === published.id ? { ...quiz, ...published } : quiz)))
  }

  return (
    <>
      <CreateQuizForm
        courseId={courseId}
        accessToken={accessToken}
        onCreated={() => setReload(count => count + 1)}
      />
      <h3>הבחנים בקורס</h3>
      {!quizzes && !error && <p role="status">טוען בחנים…</p>}
      {error && (
        <>
          <p role="alert" style={{ color: 'crimson' }}>{error}</p>
          <button type="button" onClick={() => setReload(count => count + 1)}>ניסיון חוזר</button>
        </>
      )}
      {quizzes?.length === 0 && <p>עדיין אין בחנים בקורס זה.</p>}
      {quizzes?.length > 0 && (
        <ul>
          {quizzes.map(quiz => (
            <li key={quiz.id}>
              <h4>{quiz.title}</h4>
              <p>
                מצב: {STATUS_TEXT[quizStatus(quiz)]}
                {quiz.is_published && `. פתיחה: ${formatTime(quiz.opens_at)}, סגירה: ${formatTime(quiz.closes_at)}`}
              </p>
              <QuizContent courseId={courseId} quiz={quiz} accessToken={accessToken} />
              <PublishQuizForm
                courseId={courseId}
                quiz={quiz}
                accessToken={accessToken}
                onPublished={showPublished}
              />
              <PublishResultsButton
                courseId={courseId}
                quiz={quiz}
                accessToken={accessToken}
                onPublished={showPublished}
              />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function QuizContent({ courseId, quiz, accessToken }) {
  const [open, setOpen] = useState(false)
  const [content, setContent] = useState(null)
  const [error, setError] = useState('')

  async function toggle() {
    setOpen(!open)
    if (open || content) return
    setError('')
    try {
      setContent(await getQuiz(courseId, quiz.id, accessToken))
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  return (
    <>
      <button type="button" aria-expanded={open} onClick={toggle}>
        {open ? 'הסתרת השאלות' : 'הצגת השאלות'}
      </button>
      {open && !content && !error && <p role="status">טוען שאלות…</p>}
      {open && error && <p role="alert">{error}</p>}
      {open && content && (
        <ol>
          {content.questions.map(question => (
            <li key={question.id}>
              {question.question_text}
              <ul>
                {question.options.map(option => (
                  <li key={option.id}>
                    {option.option_text}{option.is_correct && <strong> (תשובה נכונה)</strong>}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ol>
      )}
    </>
  )
}
