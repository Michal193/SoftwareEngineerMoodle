// Task 192: Frontend - Build the Practice Results UI (US 88)
// The parent page fetches the practice results from the server and passes them in.
// Shows a loading state, a success message when every answer is correct, or the list
// of wrong answers with the student's answer, the correct answer and the AI explanation.
//
// results = { wrongAnswers: [{ questionId, questionText, studentAnswer, correctAnswer, explanation }] }
// explanation can be empty/null when the AI could not produce one: the results are still shown.
//
// The data comes from the server, so it is validated before it is shown: anything that is not in the
// expected shape displays an error message instead of crashing the page.

const TEXT = {
  loading: 'טוען תוצאות…',
  success: 'כל הכבוד! כל התשובות נכונות.',
  title: 'שאלות שענית עליהן בצורה שגויה',
  yourAnswer: 'התשובה שלך',
  correctAnswer: 'התשובה הנכונה',
  explanation: 'הסבר',
  noAnswer: 'לא נענתה',
  noExplanation: 'לא ניתן היה להפיק הסבר כרגע. תוצאות התרגול נשמרו.',
  error: 'אירעה שגיאה בטעינת התוצאות. נסו שוב מאוחר יותר.',
  invalidData: 'התוצאות שהתקבלו אינן תקינות. נסו שוב מאוחר יותר.',
}

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

const isNonEmptyText = value => typeof value === 'string' && value.trim() !== ''
const isAnswer = value => typeof value === 'string' || typeof value === 'number'

function isValidWrongAnswer(item) {
  return (
    item !== null &&
    typeof item === 'object' &&
    isNonEmptyText(item.questionText) &&
    isAnswer(item.studentAnswer) && // can be '' when the student left the question blank
    (isNonEmptyText(item.correctAnswer) || typeof item.correctAnswer === 'number')
  )
}

// Returns the wrong answers that can be shown, or null when `results` cannot be displayed at all.
function getWrongAnswers(results) {
  if (results === null || typeof results !== 'object' || !Array.isArray(results.wrongAnswers)) {
    return null
  }
  const valid = results.wrongAnswers.filter(isValidWrongAnswer)
  // Items were received but none of them is usable: that is a data problem, not "all answers correct".
  if (results.wrongAnswers.length > 0 && valid.length === 0) return null
  return valid
}

export default function PracticeResults({ results, isLoading = false, error = '' }) {
  if (isLoading) {
    return <p dir="rtl" role="status" style={box}>{TEXT.loading}</p>
  }

  if (error) {
    return <p dir="rtl" role="alert" style={{ ...box, color: 'var(--pink)' }}>{TEXT.error}</p>
  }

  if (results === null || results === undefined) return null

  const wrongAnswers = getWrongAnswers(results)

  if (wrongAnswers === null) {
    return <p dir="rtl" role="alert" style={{ ...box, color: 'var(--pink)' }}>{TEXT.invalidData}</p>
  }

  if (wrongAnswers.length === 0) {
    return (
      <p dir="rtl" role="status" style={{ ...box, color: 'var(--success)', fontWeight: 'bold' }}>
        {TEXT.success}
      </p>
    )
  }

  return (
    <section dir="rtl" style={{ fontFamily: 'Arial, sans-serif' }}>
      <h2>{TEXT.title}</h2>
      {wrongAnswers.map((item, index) => (
        <article key={`${item.questionId ?? 'q'}-${index}`} style={box}>
          <p><strong>{item.questionText}</strong></p>
          <p className="error-text">
            {TEXT.yourAnswer}: {String(item.studentAnswer).trim() === '' ? TEXT.noAnswer : item.studentAnswer}
          </p>
          <p style={{ color: 'var(--success)' }}>{TEXT.correctAnswer}: {item.correctAnswer}</p>
          <p style={{ background: 'var(--surface-raised)', borderRadius: 6, padding: 12 }}>
            <strong>{TEXT.explanation}:</strong>{' '}
            {isNonEmptyText(item.explanation) ? item.explanation : TEXT.noExplanation}
          </p>
        </article>
      ))}
    </section>
  )
}
