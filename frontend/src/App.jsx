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
import CourseMaterialsList from './features/courses/course-materials/CourseMaterialsList.jsx'
import RoleDashboard from './features/core/RoleDashboard.jsx'
import ProtectedRoute from './features/core/ProtectedRoute.jsx'

const POLL_INTERVAL_MS = 10000
const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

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
  const [courseId, setCourseId] = useState('course-1')
  const [courseRole, setCourseRole] = useState('Student')
  const [useCourseMock, setUseCourseMock] = useState(true)
  const [summaryDraft, setSummaryDraft] = useState(null)
  const [screen, setScreen] = useState('login')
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
      </>}
      {session && <button onClick={() => navigate('assignments')}>מטלות קורס</button>}{' '}
      {session && <button onClick={() => navigate('courses')}>נושאים וחומרי לימוד</button>}{' '}
      {session && <button onClick={() => navigate('course-materials')}>הורדת חומרי קורס (Team 1)</button>}{' '}
      {session?.user.role === 'student' && <button onClick={() => navigate('student-tasks')}>רשימת המשימות שלי</button>}{' '}
      {session && <button onClick={() => navigate('notifications-settings')}>הגדרות התראות</button>}{' '}
      {session && <button type="button" onClick={handleDemoGradeNotification}>הדמיית התראת ציון (דמו)</button>}{' '}
      <button onClick={() => navigate('infra')}>בדיקת תשתית</button>
    </nav>
    {notice && <p role="status">{notice}</p>}
    {demoNotice && session && <p role="status">{demoNotice}</p>}
    <ProtectedRoute session={session} screen={screen} onHome={() => navigate('login')}>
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
      screen === 'courses' && session ?
      <main><CoursesWorkspace session={session} /></main> :
      screen === 'course-materials' && session ?
      <main>
        <section dir="rtl">
          <h1>הורדת חומרי קורס</h1>
          {/* TODO: Replace temporary courseId and role switcher with Core auth context (GET /me/role) once team-core merges */}
          <div style={box}>
            <label>
              מזהה קורס:{' '}
              <input
                value={courseId}
                onChange={event => setCourseId(event.target.value)}
              />
            </label>{' '}
            <label>
              תפקיד זמני:{' '}
              <select
                value={courseRole}
                onChange={event => setCourseRole(event.target.value)}
              >
                <option value="Student">Student / סטודנטית</option>
                <option value="Lecturer">Lecturer / מרצה</option>
              </select>
            </label>{' '}
            <label>
              <input
                type="checkbox"
                checked={useCourseMock}
                onChange={event => setUseCourseMock(event.target.checked)}
              />
              נתוני הדגמה (Mock)
            </label>
            <p>
              בחירת התפקיד היא זמנית בלבד ואינה עוקפת את בדיקת ההרשאות בשרת.
            </p>
          </div>
          <CourseMaterialsList
            courseId={courseId.trim() || 'course-1'}
            role={courseRole}
            useMock={useCourseMock}
            authToken={session.access_token}
          />
        </section>
      </main> :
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
      </main> : session ?
      <RoleDashboard session={session} onNavigate={navigate} onSignOut={signOut} /> :
      <LoginForm onLogin={handleLogin} />}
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
