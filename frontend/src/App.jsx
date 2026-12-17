import { useCallback, useEffect, useState } from 'react'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import CourseAssignmentsSection from './features/courses/CourseAssignmentsSection.jsx'
import AssignmentDashboard from './features/analytics/AssignmentDashboard.jsx'
import CourseAnalyticsDashboard from './features/analytics/CourseAnalyticsDashboard.jsx'
import InfraCheck from './features/InfraCheck.jsx'
import LoginForm from './features/auth/LoginForm.jsx'
import RegisterForm from './features/auth/RegisterForm.jsx'
import ProfileForm from './features/profile/ProfileForm.jsx'
import GradeDashboard from './features/analytics/GradeDashboard.jsx'

export default function App() {
  const [session, setSession] = useState(null)
  const [screen, setScreen] = useState('login')
  const [notice, setNotice] = useState('')

  const endSession = useCallback(() => {
    setSession(null)
    setScreen('login')
    setNotice('ההתחברות הסתיימה. יש להתחבר מחדש.')
  }, [])

  useEffect(() => {
    if (!session) return
    const timer = setTimeout(endSession, session.expires_in * 1000)
    return () => clearTimeout(timer)
  }, [session, endSession])

  function navigate(nextScreen) {
    setNotice('')
    setScreen(nextScreen)
  }

  function registered(message) {
    setNotice(message)
    setScreen('login')
  }
  return <div dir="rtl">
    <nav aria-label="ניווט ראשי">
      <button onClick={() => navigate('login')}>{session ? 'עמוד הבית' : 'התחברות'}</button>{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('grades')}>לוח ציונים</button>}{' '}
      {!session && <button onClick={() => navigate('register')}>הרשמה</button>}{' '}
      {session && <button onClick={() => navigate('profile')}>הפרופיל שלי</button>}{' '}
      {session?.user.role === 'student' && <>
        <button onClick={() => navigate('summary')}>סיכום חומר לימודי</button>{' '}
        <button onClick={() => navigate('saved-summaries')}>סיכומים שמורים</button>{' '}
        <button onClick={() => navigate('practice')}>תרגול וסימולציה</button>{' '}
        <button onClick={() => navigate('suggestions')}>משוב על מטלות</button>{' '}
      </>}
      {session && <button onClick={() => navigate('assignments')}>מטלות קורס</button>}{' '}
      {session?.user.role === 'lecturer' && <button onClick={() => navigate('course-analytics')}>ניתוח קורס</button>}{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('student-tasks')}>רשימת המשימות שלי</button>}{' '}
      <button onClick={() => navigate('infra')}>בדיקת תשתית</button>
    </nav>
    {notice && <p role="status">{notice}</p>}
    {screen === 'grades' && session?.user.role === 'student' ?
      <main><GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} /></main> :
      screen === 'infra' ? <InfraCheck /> : screen === 'register' && !session ?
      <RegisterForm onRegistered={registered} /> : screen === 'profile' && session ?
      <ProfileForm session={session} onSessionExpired={endSession} /> : screen === 'summary' && session ?
      <main><AISummary session={session} onSessionExpired={endSession} /></main> :
      screen === 'saved-summaries' && session ?
      <SavedSummaries key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'practice' && session ?
      <AIPractice key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'suggestions' && session ?
      <StudentSuggestions key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'assignments' && session ?
      <main><CourseAssignmentsSection /></main> :
      screen === 'course-analytics' && session?.user.role === 'lecturer' ?
      <CourseAnalyticsDashboard token={session.access_token} /> :
      screen === 'student-tasks' && session?.user.role === 'student' ?
      <main><AssignmentDashboard token={session.access_token} /></main> : session ? <main>
      <h1>עמוד הבית</h1><p>התחברת בהצלחה.</p>
      <button onClick={endSession}>סיום ההתחברות במסך זה</button>
    </main> : <LoginForm onLogin={setSession} />}
  </div>
}
