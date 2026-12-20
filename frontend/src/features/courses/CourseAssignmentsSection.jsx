import { useState } from 'react'
import PublishAssignmentForm from './PublishAssignmentForm.jsx'
import SubmitAssignmentForm from './SubmitAssignmentForm.jsx'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

function formatDueDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('he-IL')
}

export default function CourseAssignmentsSection({ session }) {
  const [courseId, setCourseId] = useState('course-1')
  const [role, setRole] = useState('lecturer')
  const [assignments, setAssignments] = useState([])

  const courseAssignments = assignments.filter(item => item.course_id === courseId)

  function addPublishedAssignment(assignment) {
    setAssignments(current => [...current, assignment])
  }

  return (
    <section dir="rtl" style={box}>
      <h2>מטלות הקורס</h2>
      <div>
        <label htmlFor="course-id">מזהה קורס</label>
        <input
          id="course-id"
          value={courseId}
          onChange={event => setCourseId(event.target.value)}
        />
      </div>
      <div>
        <label htmlFor="course-role">תפקיד</label>
        {/* TODO: replace with Team Core GET /me/role once merged */}
        <select id="course-role" value={role} onChange={event => setRole(event.target.value)}>
          <option value="lecturer">מרצה</option>
          <option value="student">סטודנטית</option>
        </select>
      </div>

      {role === 'lecturer' && (
        <PublishAssignmentForm
          courseId={courseId}
          onPublished={addPublishedAssignment}
        />
      )}

      <section aria-label="מטלות שפורסמו">
        <h3>מטלות שפורסמו</h3>
        {courseAssignments.length === 0 ? (
          <p>עדיין לא פורסמו מטלות בקורס זה.</p>
        ) : (
          <ul>
            {courseAssignments.map(assignment => (
              <li key={assignment.id}>
                <article>
                  <h4>{assignment.title}</h4>
                  <p>{assignment.instructions}</p>
                  <p>מועד הגשה: {formatDueDate(assignment.due_date)}</p>
                  {assignment.topic_id && <p>מזהה נושא: {assignment.topic_id}</p>}
                  {role === 'student' && (
                    <>
                      {/* TODO: Replace temporary role and assignment state with Core auth and US 56 data. */}
                      <SubmitAssignmentForm
                        courseId={courseId}
                        assignment={assignment}
                        accessToken={session?.access_token}
                      />
                    </>
                  )}
                </article>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  )
}
