import { useCallback, useEffect, useRef, useState } from 'react'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import CourseAssignmentsSection from './features/courses/CourseAssignmentsSection.jsx'
import AssignmentDashboard from './features/analytics/AssignmentDashboard.jsx'
import InfraCheck from './features/InfraCheck.jsx'
import LoginForm from './features/auth/LoginForm.jsx'
import RegisterForm from './features/auth/RegisterForm.jsx'
import ProfileForm from './features/profile/ProfileForm.jsx'
import GradeDashboard from './features/analytics/GradeDashboard.jsx'

export default function App() {
  const [login, setLogin] = useState(null)
  const [summaryDraft, setSummaryDraft] = useState(null)
  const [screen, setScreen] = useState('login')
  const [notice, setNotice] = useState('')
  const lifecycle = useRef(null)
  const session = login?.session
  const instance = login?.instance

  const showLogin = useCallback(() => {
    setLogin(null)
    setScreen('login')
    setNotice('ההתחברות הסתיימה. יש להתחבר מחדש.')
  }, [])

  const expireSession = useCallback(() => {
    if (!instance || lifecycle.current?.instance !== instance || lifecycle.current.expired) return
    lifecycle.current.expired = true
    showLogin()
  }, [instance, showLogin])

  function handleLogin(session) {
    const instance = Symbol()
    lifecycle.current = { instance, expired: false }
    setSummaryDraft(draft => (
      session.user.role === 'student' && draft?.ownerId === session.user.id ? draft : null
    ))
    setLogin({ session, instance })
  }

  function signOut() {
    lifecycle.current = null
    setSummaryDraft(null)
    showLogin()
  }

  function preserveSummaryOnExpiration(summary) {
    // A save can report 401 after the timer expired, but only for the same login instance.
    if (!instance || lifecycle.current?.instance !== instance || session.user.role !== 'student') return
    setSummaryDraft({ ownerId: session.user.id, summary })
    expireSession()
  }

  function discardSummaryDraft() {
    if (instance && lifecycle.current?.instance === instance && !lifecycle.current.expired) {
      setSummaryDraft(null)
    }
  }

  useEffect(() => {
    if (!session) return
    const timer = setTimeout(expireSession, session.expires_in * 1000)
    return () => clearTimeout(timer)
  }, [session, expireSession])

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
      {session?.user.role === 'student' && <button onClick={() => navigate('student-tasks')}>רשימת המשימות שלי</button>}{' '}
      <button onClick={() => navigate('infra')}>בדיקת תשתית</button>
    </nav>
    {notice && <p role="status">{notice}</p>}
    {screen === 'grades' && session?.user.role === 'student' ?
      <main><GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} /></main> :
      screen === 'infra' ? <InfraCheck /> : screen === 'register' && !session ?
      <RegisterForm onRegistered={registered} /> : screen === 'profile' && session ?
      <ProfileForm session={session} onSessionExpired={expireSession} /> : screen === 'summary' && session?.user.role === 'student' ?
      <main><AISummary
        session={session}
        onSessionExpired={expireSession}
        onSaveSessionExpired={preserveSummaryOnExpiration}
        draft={summaryDraft?.ownerId === session.user.id ? summaryDraft.summary : null}
        onDiscardDraft={discardSummaryDraft}
      /></main> :
      screen === 'saved-summaries' && session ?
      <SavedSummaries key={session.user.id} session={session} onSessionExpired={expireSession} /> :
      screen === 'practice' && session ?
      <AIPractice key={session.user.id} session={session} onSessionExpired={expireSession} /> :
      screen === 'suggestions' && session ?
      <StudentSuggestions key={session.user.id} session={session} onSessionExpired={expireSession} /> :
      screen === 'assignments' && session ?
      <main><CourseAssignmentsSection /></main> :
      screen === 'student-tasks' && session?.user.role === 'student' ?
      <main><AssignmentDashboard token={session.access_token} /></main> : session ? <main>
      <h1>עמוד הבית</h1><p>התחברת בהצלחה.</p>
      <button onClick={signOut}>סיום ההתחברות במסך זה</button>
    </main> : <LoginForm onLogin={handleLogin} />}
  </div>
}
