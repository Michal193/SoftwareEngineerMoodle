// Task 192: Frontend - Build the Practice Results UI (US 88)
// The parent page fetches the practice results from the server and passes them in.
// Shows a loading state, a success message when every answer is correct, or the list
// of wrong answers with the student's answer, the correct answer and the AI explanation.
//
// results = { wrongAnswers: [{ questionId, questionText, studentAnswer, correctAnswer, explanation }] }
// explanation can be empty/null when the AI could not produce one: the results are still shown.

const TEXT = {
  loading: 'טוען תוצאות…',
  success: 'כל הכבוד! כל התשובות נכונות.',
  title: 'שאלות שענית עליהן בצורה שגויה',
  yourAnswer: 'התשובה שלך',
  correctAnswer: 'התשובה הנכונה',
  explanation: 'הסבר',
  noExplanation: 'לא ניתן היה להפיק הסבר כרגע. תוצאות התרגול נשמרו.',
  error: 'אירעה שגיאה בטעינת התוצאות. נסו שוב מאוחר יותר.',
}

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

export default function PracticeResults({ results, isLoading = false, error = '' }) {
  if (isLoading) {
    return <p dir="rtl" role="status" style={box}>{TEXT.loading}</p>
  }

  if (error) {
    return <p dir="rtl" role="alert" style={{ ...box, color: 'crimson' }}>{TEXT.error}</p>
  }

  if (!results) return null

  if (results.wrongAnswers.length === 0) {
    return (
      <p dir="rtl" role="status" style={{ ...box, color: 'green', fontWeight: 'bold' }}>
        {TEXT.success}
      </p>
    )
  }

  return (
    <section dir="rtl" style={{ fontFamily: 'Arial, sans-serif' }}>
      <h2>{TEXT.title}</h2>
      {results.wrongAnswers.map(item => (
        <article key={item.questionId} style={box}>
          <p><strong>{item.questionText}</strong></p>
          <p style={{ color: 'crimson' }}>{TEXT.yourAnswer}: {item.studentAnswer}</p>
          <p style={{ color: 'green' }}>{TEXT.correctAnswer}: {item.correctAnswer}</p>
          <p style={{ background: '#f4f6fb', borderRadius: 6, padding: 12 }}>
            <strong>{TEXT.explanation}:</strong>{' '}
            {item.explanation && item.explanation.trim() ? item.explanation : TEXT.noExplanation}
          </p>
        </article>
      ))}
    </section>
  )
}
