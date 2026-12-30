import { useEffect, useState } from 'react'
import { ROLE_NAMES, STAFF } from './courseRoles.js'
import { getMyCourses } from './coursesApi.js'
import ErrorBoundary from './ErrorBoundary.jsx'
import StaffQuizzes from './StaffQuizzes.jsx'
import StudentQuizzes from './StudentQuizzes.jsx'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

// AB#281: a crash in this screen shows a message instead of a blank page.
export default function QuizzesSection({ session }) {
  return <ErrorBoundary><QuizzesContent session={session} /></ErrorBoundary>
}

function QuizzesContent({ session }) {
  const accessToken = session?.access_token
  const [courses, setCourses] = useState(null) // null until the list arrives
  const [courseId, setCourseId] = useState('')
  const [startedQuiz, setStartedQuiz] = useState(null)
  const [error, setError] = useState('')
  const course = courses?.find(item => item.id === courseId)
  // Only decides what to display. backend-courses and the database check every action again.
  const isStaff = STAFF.includes(course?.role) && STAFF.includes(session?.user?.role)

  async function loadCourses() {
    setError('')
    try {
      const result = await getMyCourses(accessToken)
      setCourses(result)
      setCourseId(current => (result.some(item => item.id === current) ? current : result[0]?.id ?? ''))
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  useEffect(() => {
    loadCourses()
  }, [accessToken])

  return (
    <section dir="rtl" style={box}>
      <h2>בחנים</h2>
      {!courses && !error && <p role="status">טוען קורסים…</p>}
      {error && !courses && (
        <>
          <p role="alert" style={{ color: 'crimson' }}>{error}</p>
          <button type="button" onClick={loadCourses}>ניסיון חוזר</button>
        </>
      )}
      {courses?.length === 0 && <p>עדיין אין קורסים שמשויכים אלייך.</p>}
      {course && (
        <p>
          <label>
            קורס:{' '}
            <select value={courseId} onChange={event => { setCourseId(event.target.value); setStartedQuiz(null) }}>
              {courses.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          </label>{' '}
          <span>התפקיד שלך בקורס: {ROLE_NAMES[course.role] ?? course.role}</span>
        </p>
      )}
      {/* key: every course starts with an empty form and its own list */}
      {course && isStaff && <StaffQuizzes key={courseId} courseId={courseId} accessToken={accessToken} />}
      {course && !isStaff && !startedQuiz && (
        <StudentQuizzes key={courseId} courseId={courseId} accessToken={accessToken} onStart={setStartedQuiz} />
      )}
      {course && !isStaff && startedQuiz && (
        // The questions screen of US 67 (AB#273) replaces this message.
        <>
          <h3>{startedQuiz.title}</h3>
          <p role="status">הבוחן פתוח, אבל מסך המענה על השאלות עדיין לא זמין.</p>
          <button type="button" onClick={() => setStartedQuiz(null)}>חזרה לרשימת הבחנים</button>
        </>
      )}
    </section>
  )
}
