// #238: the dashboard shown right after login. It depends only on session.user.role,
// and lists only the screens that role is allowed to open.
// `screen` values are the ones App.jsx already knows.
export const ROLE_DASHBOARDS = {
  student: {
    title: 'לוח בקרה – סטודנט',
    items: [
      ['course-library', 'הקורסים שלי'],
      ['student-tasks', 'רשימת המשימות שלי'],
      ['grades', 'לוח ציונים'],
      ['summary', 'סיכום חומר לימודי'],
      ['saved-summaries', 'סיכומים שמורים'],
      ['practice', 'תרגול וסימולציה'],
      ['suggestions', 'משוב על מטלות'],
      ['approved-feedback', 'ציון ומשוב מאושר'],
      ['assignments', 'מטלות קורס'],
      ['courses', 'נושאים וחומרי לימוד'],
      ['notifications-settings', 'הגדרות התראות'],
      ['profile', 'הפרופיל שלי'],
    ],
  },
  lecturer: {
    title: 'לוח בקרה – מרצה',
    items: [['assignments', 'מטלות קורס'], ['initial-review', 'בדיקה ראשונית'], ['feedback-review', 'אישור משוב AI'], ['courses', 'נושאים וחומרי לימוד'], ['notifications-settings', 'הגדרות התראות'], ['profile', 'הפרופיל שלי']],
  },
  teaching_assistant: {
    title: 'לוח בקרה – מתרגל',
    items: [['assignments', 'מטלות קורס'], ['initial-review', 'בדיקה ראשונית'], ['feedback-review', 'אישור משוב AI'], ['courses', 'נושאים וחומרי לימוד'], ['notifications-settings', 'הגדרות התראות'], ['profile', 'הפרופיל שלי']],
  },
  admin: {
    title: 'לוח בקרה – אדמין',
    items: [['user-import', 'ייבוא משתמשים'], ['user-blocking', 'חסימת משתמשים'],
      ['assignments', 'מטלות קורס'], ['courses', 'נושאים וחומרי לימוד'],
      ['notifications-settings', 'הגדרות התראות'], ['profile', 'הפרופיל שלי']],
  },
}

export default function RoleDashboard({ session, onNavigate, onSignOut, children }) {
  const dashboard = ROLE_DASHBOARDS[session.user.role]

  // Never guess a default role (same rule as the backend, #237).
  if (!dashboard) {
    return <main>
      <h1>עמוד הבית</h1>
      <p role="alert">לא זוהה תפקיד לחשבון. יש לפנות למנהל המערכת.</p>
      <button onClick={onSignOut}>סיום ההתחברות במסך זה</button>
    </main>
  }

  return <main>
    <h1>{dashboard.title}</h1>
    {session.user.username && <p>שלום {session.user.username}</p>}
    <p>התחברת בהצלחה.</p>
    {children}
    <ul className="dashboard-links">
      {dashboard.items.map(([screen, label]) =>
        <li key={screen}>
          {/* Distinguish the dashboard shortcut from the Dock button. */}
          <button aria-label={`מעבר אל ${label}`} onClick={() => onNavigate(screen)}>{label}</button>
        </li>)}
    </ul>
    <button onClick={onSignOut}>סיום ההתחברות במסך זה</button>
  </main>
}
