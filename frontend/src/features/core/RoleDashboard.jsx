// #238: the dashboard shown right after login. It depends only on session.user.role.
// The screens come from the shared list in permissions.js (AB#322), the same one the menu uses.
import { screensFor } from './permissions.js'

const dashboard = (title, role) => ({
  title,
  items: screensFor(role).map(({ screen, label }) => [screen, label]),
})

export const ROLE_DASHBOARDS = {
  student: dashboard('לוח בקרה – סטודנט', 'student'),
  lecturer: dashboard('לוח בקרה – מרצה', 'lecturer'),
  teaching_assistant: dashboard('לוח בקרה – מתרגל', 'teaching_assistant'),
  admin: dashboard('לוח בקרה – אדמין', 'admin'),
}

export default function RoleDashboard({ session, onNavigate, onSignOut }) {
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
    <ul>
      {dashboard.items.map(([screen, label]) =>
        <li key={screen}>
          {/* The accessible name differs from the top nav button so both can coexist. */}
          <button aria-label={`מעבר אל ${label}`} onClick={() => onNavigate(screen)}>{label}</button>
        </li>)}
    </ul>
    <button onClick={onSignOut}>סיום ההתחברות במסך זה</button>
  </main>
}
