import { useCallback, useEffect, useRef, useState } from 'react'
import book from './assets/moodle-book.png'
import PageDock from './components/PageDock.jsx'
import LearningDashboard from './features/courses/LearningDashboard.jsx'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import InitialReview from './features/ai/InitialReview.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import ApprovedFeedback from './features/ai/ApprovedFeedback.jsx'
import FeedbackReview from './features/ai/FeedbackReview.jsx'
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
import RoleDashboard, { ROLE_DASHBOARDS } from './features/core/RoleDashboard.jsx'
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
  const [recentCourseId, setRecentCourseId] = useState('')
  const content = useRef(null)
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
  const pageKey = session && screen === 'login' ? 'home' : screen
  const previousPage = useRef(pageKey)
  useEffect(() => {
    if (previousPage.current === pageKey) return
    previousPage.current = pageKey
    // Preserve the 403 heading's own focus when ProtectedRoute rejects a screen.
    if (!content.current?.contains(document.activeElement)) content.current?.focus()
  }, [pageKey])

  const isActiveSession = useCallback(() =>
    Boolean(instance && lifecycle.current?.instance === instance && !lifecycle.current.expired),
  [instance])

  const showLogin = useCallback(() => {
    setLogin(null)
    setRecentCourseId('')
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

  const signedInRole = session?.user.role
  const authScreen = !session && ['login', 'register', 'forgot-password', 'reset-password'].includes(screen)
  const signedInPages = [
    ['login', 'עמוד הבית'],
    ...(ROLE_DASHBOARDS[signedInRole]?.items ?? []),
    ['infra', 'בדיקת תשתית'],
  ]
  const activeScreen = screen === 'course-details' ? 'course-library' : screen === 'grade-view' ? 'grades' : screen
  const learningProps = {
    session, recentCourseId,
    onOpenCourse(id) {
      setRecentCourseId(id)
      navigate('course-details')
    },
    onNavigate: navigate,
    onSessionExpired: expireSession,
  }

  return <div className={session ? 'site site--signed-in' : 'site'} dir="rtl">
    <a className="skip-link" href="#page-content" onClick={event => {
      event.preventDefault()
      content.current?.focus()
    }}>דילוג לתוכן העמוד</a>
    <header className="site-header">
      <button type="button" className="brand" dir="ltr" onClick={() => navigate('login')}>
        <img src={book} alt="" width={43} height={22} /><span>Moodle</span>
      </button>
      {!session && <nav className="auth-nav" aria-label="ניווט ראשי">
        <button type="button" aria-current={screen === 'login' ? 'page' : undefined}
          onClick={() => navigate('login')}>התחברות</button>
        <button type="button" aria-current={screen === 'register' ? 'page' : undefined}
          onClick={() => navigate('register')}>הרשמה</button>
      </nav>}
      {session
        ? <button type="button" className="header-action" onClick={signOut}>יציאה</button>
        : <button type="button" className="header-action" onClick={() => navigate('infra')}>בדיקת תשתית</button>}
    </header>
    {session && <PageDock pages={signedInPages} activePage={activeScreen} onNavigate={navigate} />}
    <div className="site-layout">
      {notice && <p className="site-notice" role="status">{notice}</p>}
      {demoNotice && session && <p className="site-notice" role="status">{demoNotice}</p>}
      <div key={pageKey} id="page-content" ref={content} tabIndex={-1} role="region" aria-label="תוכן העמוד"
        className={authScreen ? 'screen screen--auth page-enter' : 'screen screen-body page-enter'}>
        {authScreen && <div className="auth-art" aria-hidden="true"><img src={book} alt="" width={1774} height={887} /></div>}
        <div className={authScreen ? 'auth-body' : undefined}>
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
              screen === 'course-library' && signedInRole === 'student' ?
              <LearningDashboard {...learningProps} screen="courses" /> :
              screen === 'course-details' && signedInRole === 'student' ?
              <LearningDashboard {...learningProps} screen="course" courseId={recentCourseId} /> :
              screen === 'courses' && session ?
              <main><CoursesWorkspace session={session} /></main> :
              screen === 'assignments' && session ?
              <main><CourseAssignmentsSection session={session} /></main> :
              screen === 'student-tasks' && session?.user.role === 'student' ?
              <main><AssignmentDashboard token={session.access_token} /></main> :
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
              <RoleDashboard session={session} onNavigate={navigate} onSignOut={signOut}>
                {signedInRole === 'student' && <LearningDashboard {...learningProps} screen="home" />}
                <button type="button" onClick={handleDemoGradeNotification}>הדמיית התראת ציון (דמו)</button>
              </RoleDashboard> : <>
              <LoginForm onLogin={handleLogin} />
              <button type="button" className="auth-switch" onClick={() => navigate('forgot-password')}>שכחתי סיסמה</button>
            </>}
          </ProtectedRoute>
        </div>
      </div>
    </div>
    {session && (
      <NotificationToast
        toasts={toasts}
        onDismiss={handleDismissToast}
        onSelectToast={handleSelectToast}
      />
    )}
  </div>
}
