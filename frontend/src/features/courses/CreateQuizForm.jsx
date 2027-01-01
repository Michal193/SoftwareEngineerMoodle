import { useState } from 'react'
import { draftErrors, MIN_OPTIONS, newDraft, newOption, newQuestion, toQuiz } from './quizDraft.js'
import { createQuiz } from './quizzesApi.js'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

// US 59: the lecturer writes a multiple-choice quiz. Everything stays on the screen when saving fails.
export default function CreateQuizForm({ courseId, accessToken, onCreated }) {
  const [draft, setDraft] = useState(newDraft)
  const [errors, setErrors] = useState(null)
  const [serverError, setServerError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)

  function change(changes) {
    setDraft(current => ({ ...current, ...changes }))
    setNotice('')
  }

  function changeQuestion(key, changes) {
    change({
      questions: draft.questions.map(question => (
        question.key === key ? { ...question, ...changes } : question
      )),
    })
  }

  async function submit(event) {
    event.preventDefault()
    if (saving) return
    const found = draftErrors(draft)
    setErrors(found)
    setServerError('')
    setNotice('')
    if (found) return

    setSaving(true)
    try {
      const quiz = await createQuiz(courseId, toQuiz(draft), accessToken)
      setDraft(newDraft())
      setNotice(`הבוחן "${quiz.title}" נשמר.`)
      onCreated(quiz)
    } catch (error) {
      setServerError(error.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section dir="rtl" style={box} aria-labelledby="create-quiz-heading">
      <h3 id="create-quiz-heading">יצירת בוחן</h3>
      <form onSubmit={submit} noValidate>
        <fieldset disabled={saving} style={{ border: 0, padding: 0, margin: 0 }}>
          <label htmlFor="quiz-title">כותרת הבוחן</label>{' '}
          <input
            id="quiz-title"
            value={draft.title}
            onChange={event => change({ title: event.target.value })}
            aria-invalid={Boolean(errors?.title)}
            aria-describedby={errors?.title ? 'quiz-title-error' : undefined}
          />
          {errors?.title && <p id="quiz-title-error" role="alert">{errors.title}</p>}

          {draft.questions.map((question, index) => (
            <QuestionFields
              key={question.key}
              question={question}
              number={index + 1}
              errors={errors?.questions[question.key]}
              onChange={changes => changeQuestion(question.key, changes)}
              onRemove={draft.questions.length > 1 && (() => change({
                questions: draft.questions.filter(item => item.key !== question.key),
              }))}
            />
          ))}

          <button type="button" onClick={() => change({ questions: [...draft.questions, newQuestion()] })}>
            הוספת שאלה
          </button>{' '}
          <button type="submit">{saving ? 'שומר…' : 'שמירת הבוחן'}</button>
        </fieldset>
      </form>
      {errors && <p role="alert">הבוחן לא נשמר. יש לתקן את השדות המסומנים.</p>}
      {serverError && <p role="alert" style={{ color: 'crimson' }}>{serverError}</p>}
      {notice && <p role="status">{notice}</p>}
    </section>
  )
}

function QuestionFields({ question, number, errors, onChange, onRemove }) {
  const errorId = `${question.key}-errors`

  function removeOption(key) {
    onChange({
      options: question.options.filter(option => option.key !== key),
      correct: question.correct === key ? null : question.correct,
    })
  }

  return (
    <fieldset style={{ ...box, marginTop: 16 }} aria-describedby={errors ? errorId : undefined}>
      <legend>שאלה {number}</legend>
      <label htmlFor={question.key}>נוסח השאלה</label>{' '}
      <input
        id={question.key}
        value={question.text}
        onChange={event => onChange({ text: event.target.value })}
      />
      <p>אפשרויות תשובה (יש לסמן את התשובה הנכונה):</p>
      <ul style={{ listStyle: 'none', padding: 0 }}>
        {question.options.map((option, index) => (
          <li key={option.key}>
            <input
              type="radio"
              name={`${question.key}-correct`}
              checked={question.correct === option.key}
              onChange={() => onChange({ correct: option.key })}
              aria-label={`אפשרות ${index + 1} היא התשובה הנכונה לשאלה ${number}`}
            />{' '}
            <input
              value={option.text}
              onChange={event => onChange({
                options: question.options.map(item => (
                  item.key === option.key ? { ...item, text: event.target.value } : item
                )),
              })}
              aria-label={`אפשרות ${index + 1} לשאלה ${number}`}
            />{' '}
            {question.options.length > MIN_OPTIONS && (
              <button
                type="button"
                onClick={() => removeOption(option.key)}
                aria-label={`הסרת אפשרות ${index + 1} משאלה ${number}`}
              >
                הסרה
              </button>
            )}
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => onChange({ options: [...question.options, newOption()] })}>
        הוספת אפשרות
      </button>{' '}
      {onRemove && (
        <button type="button" onClick={onRemove} aria-label={`הסרת שאלה ${number}`}>הסרת השאלה</button>
      )}
      {errors && (
        <ul id={errorId} role="alert">{errors.map(message => <li key={message}>{message}</li>)}</ul>
      )}
    </fieldset>
  )
}
