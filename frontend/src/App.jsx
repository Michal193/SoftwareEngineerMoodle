import { useCallback, useEffect, useRef, useState } from 'react'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import CourseAssignmentsSection from './features/courses/CourseAssignmentsSection.jsx'
import CoursesWorkspace from './features/courses/CoursesWorkspace.jsx'
import AssignmentDashboard from './features/analytics/AssignmentDashboard.jsx'
import GradeDashboard from './features/analytics/GradeDashboard.jsx'
import NotificationSettingsPage from './features/analytics/NotificationSettingsPage.jsx'
import NotificationToast, { isSafeRelativeUrl } from './features/analytics/NotificationToast.jsx'
import {
  fetchUnreadNotifications,
  markNotificationRead,
  triggerSampleGradeNotification,
} from './features/analytics/notificationsApi.js'
import InfraCheck from './features/InfraCheck.jsx'
import LoginForm from './features/auth/LoginForm.jsx'
import RegisterForm from './features/auth/RegisterForm.jsx'
import ProfileForm from './features/profile/ProfileForm.jsx'
import ForgotPassword from './features/auth/ForgotPassword.jsx'
import ResetPassword from './features/auth/ResetPassword.jsx'
import { clearAuthRedirect, readAuthRedirect } from './features/auth/passwordReset.js'
import UserImportPreview from './features/core/UserImportPreview.jsx'
import UserBlocking from './features/core/UserBlocking.jsx'

const POLL_INTERVAL_MS = 10000

// TODO: placeholder view until the Courses/Grades page is integrated with backend-courses.
function GradeViewPlaceholder({ context, onHome, onOpenSettings }) {
  return (
    <section aria-labelledby="grade-placeholder-heading">
      <h1 id="grade-placeholder-heading">{context?.title || 'צפייה בציון ומשוב'}</h1>
      {context?.message && <p>{context.message}</p>}
      {context?.grade !== undefined && context?.grade !== null && (
        <p>ציון: {context.grade}</p>
      )}
      {context?.pathname && (
        <p>נתיב יעד: <code dir="ltr">{context.pathname}</code></p>
      )}
      <p>מסך הציונים המלא ישולב בהמשך במסגרת מודול הקורסים.</p>
      <button type="button" onClick={onHome}>חזרה לעמוד הבית</button>{' '}
      <button type="button" onClick={onOpenSettings}>הגדרות התראות</button>
    </section>
  )
}

export default function App() {
  const [session, setSession] = useState(null)
  // AB#219: a reset/invite link from Supabase opens the password screen.
  const [authRedirect] = useState(() => readAuthRedirect())
  const [screen, setScreen] = useState(() => (authRedirect ? 'reset-password' : 'login'))
  useEffect(() => { if (authRedirect) clearAuthRedirect() }, [authRedirect])
  const [notice, setNotice] = useState('')
  const [toasts, setToasts] = useState([])
  const [activeGradeContext, setActiveGradeContext] = useState(null)
  const [demoNotice, setDemoNotice] = useState('')
  const seenIdsRef = useRef(new Set())

  const resetNotificationState = useCallback(() => {
    setToasts([])
    seenIdsRef.current.clear()
    setActiveGradeContext(null)
    setDemoNotice('')
  }, [])

  const endSession = useCallback(() => {
    setSession(null)
    setScreen('login')
    setNotice('ההתחברות הסתיימה. יש להתחבר מחדש.')
    resetNotificationState()
  }, [resetNotificationState])

  useEffect(() => {
    resetNotificationState()
  }, [session?.user?.id, resetNotificationState])

  useEffect(() => {
    if (!session) return
    const timer = setTimeout(endSession, session.expires_in * 1000)
    return () => clearTimeout(timer)
  }, [session, endSession])

  useEffect(() => {
    const accessToken = session?.access_token
    const userId = session?.user?.id
    if (!userId) return undefined

    let cancelled = false
    const controller = new AbortController()

    async function pollNotifications() {
      const { notifications, sessionExpired } = await fetchUnreadNotifications({
        accessToken,
        userId,
        limit: 20,
        signal: controller.signal,
      })
      if (cancelled) return
      if (sessionExpired) {
        endSession()
        return
      }

      const fresh = notifications.filter(item => !seenIdsRef.current.has(item.id))
      if (fresh.length) {
        fresh.forEach(item => seenIdsRef.current.add(item.id))
        setToasts(prev => [...fresh, ...prev].slice(0, 4))
      }
    }

    pollNotifications()
    const intervalId = window.setInterval(pollNotifications, POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      controller.abort()
      window.clearInterval(intervalId)
    }
  }, [session?.access_token, session?.user?.id, endSession])

  function navigate(nextScreen) {
    setNotice('')
    setDemoNotice('')
    setScreen(nextScreen)
  }

  function registered(message) {
    setNotice(message)
    setScreen('login')
  }

  const handleDismissToast = useCallback(
    async (notificationId, { manual = false } = {}) => {
      let dismissedToast = null
      setToasts(prev => {
        dismissedToast = prev.find(item => item.id === notificationId) || null
        return prev.filter(item => item.id !== notificationId)
      })
      if (manual && session?.user?.id) {
        await markNotificationRead(dismissedToast || notificationId, {
          accessToken: session.access_token,
          userId: session.user.id,
        })
      }
    },
    [session],
  )

  const handleSelectToast = useCallback(
    async toast => {
      setToasts(prev => prev.filter(item => item.id !== toast.id))
      if (session?.user?.id) {
        await markNotificationRead(toast, {
          accessToken: session.access_token,
          userId: session.user.id,
        })
      }
      if (isSafeRelativeUrl(toast.link_url)) {
        setActiveGradeContext({ ...toast, pathname: toast.link_url })
        setNotice('')
        setDemoNotice('')
        setScreen('grade-view')
      }
    },
    [session],
  )

  // TODO: temporary demo trigger for testing NotificationToast locally until
  // backend-courses triggers POST /api/analytics/notifications/grades internally.
  async function handleDemoGradeNotification() {
    if (!session?.user?.id) return
    setDemoNotice('')
    const result = await triggerSampleGradeNotification({ userId: session.user.id })
    if (result.created && result.notification) {
      seenIdsRef.current.add(result.notification.id)
      setToasts(prev => [result.notification, ...prev].slice(0, 4))
    } else if (result.reason) {
      setDemoNotice(result.reason)
    }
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
      {session && <button onClick={() => navigate('courses')}>נושאים וחומרי לימוד</button>}{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('student-tasks')}>רשימת המשימות שלי</button>}{' '}
      {session && <button onClick={() => navigate('notifications-settings')}>הגדרות התראות</button>}{' '}
      {session && <button type="button" onClick={handleDemoGradeNotification}>הדמיית התראת ציון (דמו)</button>}{' '}
      {session?.user.role === 'admin' && <>
        <button onClick={() => navigate('user-import')}>ייבוא משתמשים</button>{' '}
        <button onClick={() => navigate('user-blocking')}>חסימת משתמשים</button>{' '}
      </>}
      <button onClick={() => navigate('infra')}>בדיקת תשתית</button>
    </nav>
    {notice && <p role="status">{notice}</p>}
    {demoNotice && session && <p role="status">{demoNotice}</p>}
    {screen === 'grades' && session?.user.role === 'student' ?
      <main><GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} /></main> :
      screen === 'infra' ? <InfraCheck /> :
      screen === 'reset-password' && !session ?
      <ResetPassword redirect={authRedirect} onDone={() => navigate('login')} onRequestNew={() => navigate('forgot-password')} /> :
      screen === 'forgot-password' && !session ?
      <ForgotPassword onBack={() => navigate('login')} /> :
      screen === 'user-import' && session?.user.role === 'admin' ?
      <main><UserImportPreview session={session} onSessionExpired={endSession} /></main> :
      screen === 'user-blocking' && session?.user.role === 'admin' ?
      <main><UserBlocking session={session} onSessionExpired={endSession} /></main> :
      screen === 'register' && !session ?
      <RegisterForm onRegistered={registered} /> : screen === 'profile' && session ?
      <ProfileForm session={session} onSessionExpired={endSession} /> : screen === 'summary' && session ?
      <main><AISummary session={session} onSessionExpired={endSession} /></main> :
      screen === 'saved-summaries' && session ?
      <SavedSummaries key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'practice' && session ?
      <AIPractice key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'suggestions' && session ?
      <StudentSuggestions key={session.user.id} session={session} onSessionExpired={endSession} /> :
      screen === 'courses' && session ?
      <main><CoursesWorkspace session={session} /></main> :
      screen === 'assignments' && session ?
      <main><CourseAssignmentsSection /></main> :
      screen === 'student-tasks' && session?.user.role === 'student' ?
      <main><AssignmentDashboard token={session.access_token} /></main> :
      screen === 'notifications-settings' && session ?
      <main><NotificationSettingsPage session={session} /></main> :
      screen === 'grade-view' && session ?
      <main>
        <GradeViewPlaceholder
          context={activeGradeContext}
          onHome={() => navigate('login')}
          onOpenSettings={() => navigate('notifications-settings')}
        />
      </main> : session ? <main>
      <h1>עמוד הבית</h1><p>התחברת בהצלחה.</p>
      <button onClick={endSession}>סיום ההתחברות במסך זה</button>
    </main> : <>
      <LoginForm onLogin={setSession} />
      <p style={{ textAlign: 'center' }}>
        <button type="button" onClick={() => navigate('forgot-password')}>שכחתי סיסמה</button>
      </p>
    </>}
    {session && (
      <NotificationToast
        toasts={toasts}
        onDismiss={handleDismissToast}
        onSelectToast={handleSelectToast}
      />
    )}
  </div>
}