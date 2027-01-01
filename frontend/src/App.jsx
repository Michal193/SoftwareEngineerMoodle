import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import AISummary from './features/ai/AISummary.jsx'
import AIPractice from './features/ai/AIPractice.jsx'
import InitialReview from './features/ai/InitialReview.jsx'
import SavedSummaries from './features/ai/SavedSummaries.jsx'
import StudentSuggestions from './features/ai/StudentSuggestions.jsx'
import ApprovedFeedback from './features/ai/ApprovedFeedback.jsx'
import FeedbackReview from './features/ai/FeedbackReview.jsx'
import CourseAssignmentsSection from './features/courses/CourseAssignmentsSection.jsx'
import QuizzesSection from './features/courses/QuizzesSection.jsx'
import AssignmentSubmissionsSection from './features/courses/AssignmentSubmissionsSection.jsx'
import CoursesWorkspace from './features/courses/CoursesWorkspace.jsx'
import CourseManagement from './features/courses/CourseManagement.jsx'
import CourseMaterialsList from './features/courses/course-materials/CourseMaterialsList.jsx'
import AssignmentDashboard from './features/analytics/AssignmentDashboard.jsx'
import CourseAnalyticsDashboard from './features/analytics/CourseAnalyticsDashboard.jsx'
import GradeDashboard from './features/analytics/GradeDashboard.jsx'
import NotificationSettingsPage from './features/analytics/NotificationSettingsPage.jsx'
import NotificationToast from './features/analytics/NotificationToast.jsx'
import { triggerSampleGradeNotification } from './features/analytics/notificationsApi.js'
import { useNotificationPolling } from './features/analytics/useNotificationPolling.js'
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
import { screensFor } from './features/core/permissions.js'
import { ROLE_CHECK_MS, fetchMyRole } from './features/core/myRole.js'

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
  const [activeGradeContext, setActiveGradeContext] = useState(null)
  const [demoNotice, setDemoNotice] = useState('')
  const resetNotificationsRef = useRef(null)

  const resetNotificationState = useCallback(() => {
    resetNotificationsRef.current?.()
    setActiveGradeContext(null)
    setDemoNotice('')
  }, [])

  const lifecycle = useRef(null)
  const session = login?.session
  const instance = login?.instance
  const expiresIn = session?.expires_in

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
    if (!instance) return
    // Tied to the login instance, so a role update (AB#323) does not restart the timer.
    const timer = setTimeout(expireSession, expiresIn * 1000)
    return () => clearTimeout(timer)
  }, [instance, expiresIn, expireSession])

  // AB#323: the role can change, or the account can be deactivated, while the user is signed in.
  const accessToken = session?.access_token
  const currentRole = session?.user.role
  useEffect(() => {
    if (!accessToken) return
    const controller = new AbortController()
    async function checkRole() {
      const answer = await fetchMyRole(accessToken, controller.signal)
      if (controller.signal.aborted || !answer) return
      if (answer.ended) return expireSession()
      if (answer.role === currentRole) return
      setLogin(current => ({
        ...current, session: { ...current.session, user: { ...current.session.user, role: answer.role } },
      }))
      setSummaryDraft(null)
      setScreen('login') // the home screen of the new role
      setNotice('התפקיד שלך במערכת השתנה, והתפריט עודכן בהתאם.')
    }
    const timer = setInterval(checkRole, ROLE_CHECK_MS)
    return () => { clearInterval(timer); controller.abort() }
  }, [accessToken, currentRole, expireSession])

  const handleNotificationNavigate = useCallback(context => {
    setActiveGradeContext(context)
    setNotice('')
    setDemoNotice('')
    setScreen('grade-view')
  }, [])

  const {
    toasts,
    handleDismissToast,
    handleSelectToast,
    pushNotification,
    resetNotifications,
  } = useNotificationPolling({
    accessToken: session?.access_token,
    userId: session?.user?.id,
    sessionKey: instance,
    onSessionExpired: expireSession,
    isSessionActive: isActiveSession,
    onNavigate: handleNotificationNavigate,
  })

  useEffect(() => {
    resetNotificationsRef.current = resetNotifications
  }, [resetNotifications])

  function navigate(nextScreen) {
    setNotice('')
    setDemoNotice('')
    setScreen(nextScreen)
  }

  function registered(message) {
    setNotice(message)
    setScreen('login')
  }

  // TODO: temporary demo trigger for testing NotificationToast locally until
  // backend-courses triggers POST /api/analytics/notifications/grades internally.
  async function handleDemoGradeNotification() {
    if (!session?.user?.id || !isActiveSession()) return
    setDemoNotice('')
    const result = await triggerSampleGradeNotification({
      userId: session.user.id,
      accessToken: session.access_token,
    })
    if (!isActiveSession()) return
    if (result.created && result.notification) {
      pushNotification(result.notification)
    } else if (result.reason) {
      setDemoNotice(result.reason)
    }
  }

  return <div dir="rtl">
    <nav aria-label="ניווט ראשי">
      <button onClick={() => navigate('login')}>{session ? 'עמוד הבית' : 'התחברות'}</button>{' '}
      {!session && <button onClick={() => navigate('register')}>הרשמה</button>}{' '}
      {screensFor(session?.user.role).map(item => <Fragment key={item.screen}>
        <button onClick={() => navigate(item.screen)}>{item.label}</button>{' '}
      </Fragment>)}
      {session && <button type="button" onClick={handleDemoGradeNotification}>הדמיית התראת ציון (דמו)</button>}{' '}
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
      screen === 'quizzes' && session ?
      <main><QuizzesSection session={session} /></main> :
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
