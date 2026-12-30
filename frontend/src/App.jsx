import { useCallback, useEffect, useRef, useState } from 'react'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import InitialReview from './features/ai/InitialReview.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import ApprovedFeedback from './features/ai/ApprovedFeedback.jsx'
import FeedbackReview from './features/ai/FeedbackReview.jsx'
import CourseAssignmentsSection from './features/courses/CourseAssignmentsSection.jsx'
import AssignmentSubmissionsSection from './features/courses/AssignmentSubmissionsSection.jsx'
import CoursesWorkspace from './features/courses/CoursesWorkspace.jsx'
import CourseManagement from './features/courses/CourseManagement.jsx'
import CourseMaterialsList from './features/courses/course-materials/CourseMaterialsList.jsx'
import AssignmentDashboard from './features/analytics/AssignmentDashboard.jsx'
import CourseAnalyticsDashboard from './features/analytics/CourseAnalyticsDashboard.jsx'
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
import RoleDashboard from './features/core/RoleDashboard.jsx'
import ProtectedRoute from './features/core/ProtectedRoute.jsx'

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
  const [login, setLogin] = useState(null)
  const [summaryDraft, setSummaryDraft] = useState(null)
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

  const lifecycle = useRef(null)
  const session = login?.session
  const instance = login?.instance

  const isActiveSession = useCallback(() =>
    Boolean(instance && lifecycle.current?.instance === instance && !lifecycle.current.expired),
  [instance])

  const showLogin = useCallback(() => {
    setLogin(null)
    setScreen('login')
    setNotice('ההתחברות הסתיימה. יש להתחבר מחדש.')
    resetNotificationState()
  }, [resetNotificationState])

  const expireSession = useCallback(() => {
    if (!isActiveSession()) return
    lifecycle.current.expired = true
    showLogin()
  }, [isActiveSession, showLogin])

  function handleLogin(session) {
    const instance = Symbol()
    lifecycle.current = { instance, expired: false }
    setSummaryDraft(draft => (
      session.user.role === 'student' && draft?.ownerId === session.user.id ? draft : null
    ))
    resetNotificationState()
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
    if (isActiveSession()) {
      setSummaryDraft(null)
    }
  }

  useEffect(() => {
    if (!session) return
    const timer = setTimeout(expireSession, session.expires_in * 1000)
    return () => clearTimeout(timer)
  }, [session, expireSession])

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
      if (cancelled || !isActiveSession()) return
      if (sessionExpired) {
        expireSession()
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
  }, [session?.access_token, session?.user?.id, expireSession, isActiveSession])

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
      if (!isActiveSession()) return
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
    [session, isActiveSession],
  )

  const handleSelectToast = useCallback(
    async toast => {
      if (!isActiveSession()) return
      setToasts(prev => prev.filter(item => item.id !== toast.id))
      if (session?.user?.id) {
        await markNotificationRead(toast, {
          accessToken: session.access_token,
          userId: session.user.id,
        })
      }
      if (isActiveSession() && isSafeRelativeUrl(toast.link_url)) {
        setActiveGradeContext({ ...toast, pathname: toast.link_url })
        setNotice('')
        setDemoNotice('')
        setScreen('grade-view')
      }
    },
    [session, isActiveSession],
  )

  // TODO: temporary demo trigger for testing NotificationToast locally until
  // backend-courses triggers POST /api/analytics/notifications/grades internally.
  async function handleDemoGradeNotification() {
    if (!session?.user?.id || !isActiveSession()) return
    setDemoNotice('')
    const result = await triggerSampleGradeNotification({ userId: session.user.id })
    if (!isActiveSession()) return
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
        <button onClick={() => navigate('approved-feedback')}>ציון ומשוב מאושר</button>{' '}
      </>}
      {session && <button onClick={() => navigate('assignments')}>מטלות קורס</button>}{' '}
      {session?.user.role === 'lecturer' && <button onClick={() => navigate('course-analytics')}>ניתוח קורס</button>}{' '}
      {['lecturer', 'teaching_assistant'].includes(session?.user.role) && <button onClick={() => navigate('initial-review')}>בדיקה ראשונית</button>}{' '}
      {['lecturer', 'teaching_assistant'].includes(session?.user.role) && <button onClick={() => navigate('submissions')}>צפייה בהגשות</button>}{' '}
      {session && <button onClick={() => navigate('courses')}>נושאים וחומרי לימוד</button>}{' '}
      {['lecturer', 'teaching_assistant'].includes(session?.user.role) && <button onClick={() => navigate('feedback-review')}>אישור משוב AI</button>}{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('student-tasks')}>רשימת המשימות שלי</button>}{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('course-materials')}>הורדת חומרי קורס</button>}{' '}
      {session && <button onClick={() => navigate('notifications-settings')}>הגדרות התראות</button>}{' '}
      {session && <button type="button" onClick={handleDemoGradeNotification}>הדמיית התראת ציון (דמו)</button>}{' '}
      {session?.user.role === 'admin' && <>
        <button onClick={() => navigate('user-import')}>ייבוא משתמשים</button>{' '}
        <button onClick={() => navigate('user-blocking')}>חסימת משתמשים</button>{' '}
        <button onClick={() => navigate('course-management')}>ניהול קורסים</button>{' '}
      </>}
      <button onClick={() => navigate('infra')}>בדיקת תשתית</button>
    </nav>
    {notice && <p role="status">{notice}</p>}
    {demoNotice && session && <p role="status">{demoNotice}</p>}
    <ProtectedRoute session={session} screen={screen} onHome={() => navigate('login')}>
    {screen === 'grades' && session?.user.role === 'student' ?
      <main><GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} /></main> :
      screen === 'infra' ? <InfraCheck /> :
      screen === 'reset-password' && !session ?
      <ResetPassword redirect={authRedirect} onDone={() => navigate('login')} onRequestNew={() => navigate('forgot-password')} /> :
      screen === 'forgot-password' && !session ?
      <ForgotPassword onBack={() => navigate('login')} /> :
      screen === 'user-import' && session?.user.role === 'admin' ?
      <main><UserImportPreview session={session} onSessionExpired={expireSession} /></main> :
      screen === 'user-blocking' && session?.user.role === 'admin' ?
      <main><UserBlocking session={session} onSessionExpired={expireSession} /></main> :
      screen === 'course-management' && session?.user.role === 'admin' ?
      <main><CourseManagement session={session} onSessionExpired={expireSession} /></main> :
      screen === 'register' && !session ?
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
      screen === 'initial-review' && session ?
      <main><InitialReview key={session.user.id} accessToken={session.access_token} onSessionExpired={expireSession} /></main> :
      screen === 'courses' && session ?
      <main><CoursesWorkspace session={session} /></main> :
      screen === 'submissions' && ['lecturer', 'teaching_assistant'].includes(session?.user.role) ?
      <main><AssignmentSubmissionsSection accessToken={session.access_token} /></main> :
      screen === 'assignments' && session ?
      <main><CourseAssignmentsSection session={session} /></main> :
      screen === 'course-analytics' && session?.user.role === 'lecturer' ?
      <CourseAnalyticsDashboard token={session.access_token} /> :
      screen === 'student-tasks' && session?.user.role === 'student' ?
      <main><AssignmentDashboard token={session.access_token} /></main> :
      screen === 'course-materials' && session?.user.role === 'student' ?
      <main><CourseMaterialsList accessToken={session.access_token} /></main> :
      screen === 'notifications-settings' && session ?
      <main><NotificationSettingsPage session={session} /></main> :
      screen === 'approved-feedback' && session ?
      <main><ApprovedFeedback key={session.user.id} accessToken={session.access_token} onSessionExpired={expireSession} /></main> :
      screen === 'feedback-review' && session ?
      <main><FeedbackReview key={session.user.id} accessToken={session.access_token} /></main> :
      screen === 'grade-view' && session ?
      <main>
        <GradeViewPlaceholder
          context={activeGradeContext}
          onHome={() => navigate('login')}
          onOpenSettings={() => navigate('notifications-settings')}
        />
      </main> : session ?
      <RoleDashboard session={session} onNavigate={navigate} onSignOut={signOut} /> : <>
      <LoginForm onLogin={handleLogin} />
      <p style={{ textAlign: 'center' }}>
        <button type="button" onClick={() => navigate('forgot-password')}>שכחתי סיסמה</button>
      </p>
    </>}
    </ProtectedRoute>
    {session && (
      <NotificationToast
        toasts={toasts}
        onDismiss={handleDismissToast}
        onSelectToast={handleSelectToast}
      />
    )}
  </div>
}
