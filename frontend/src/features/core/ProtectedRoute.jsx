// #249: blocks a screen the signed-in role may not open and shows a 403 page instead.
// The backend guards (#240) are the real protection; this only keeps the UI honest.
import { useEffect, useRef } from 'react'

// Screens that are NOT open to every signed-in role. A screen missing here is open to all roles.
export const SCREEN_ROLES = {
  grades: ['student'],
  'grade-view': ['student'],
  'course-library': ['student'],
  'course-details': ['student'],
  'user-import': ['admin'],
  'user-blocking': ['admin'],
  'approved-feedback': ['student'],
  'feedback-review': ['lecturer', 'teaching_assistant'],
  summary: ['student'],
  'saved-summaries': ['student'],
  practice: ['student'],
  suggestions: ['student'],
  'student-tasks': ['student'],
  'initial-review': ['lecturer', 'teaching_assistant'],
}

export function Forbidden403({ onHome }) {
  const heading = useRef(null)
  useEffect(() => { heading.current?.focus() }, [])
  return <main>
    <h1 ref={heading} tabIndex={-1}>403 – אין הרשאה</h1>
    <p role="alert">אין לך הרשאה לצפות בעמוד הזה.</p>
    <button onClick={onHome}>חזרה לעמוד הבית</button>
  </main>
}

export default function ProtectedRoute({ session, screen, onHome, children }) {
  const allowed = SCREEN_ROLES[screen]
  if (session && allowed && !allowed.includes(session.user.role)) {
    return <Forbidden403 onHome={onHome} />
  }
  return children
}
