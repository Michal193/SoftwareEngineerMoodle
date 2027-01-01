// AB#322: the one list of screens. It decides what the top menu and the dashboard show,
// and which screens ProtectedRoute answers with a 403 page (AB#324).
// To add a screen, add one line here. The backend guards (#240) are the real protection.
const STUDENT = ['student']
const STAFF = ['lecturer', 'teaching_assistant']
const ADMIN = ['admin']
export const ALL_ROLES = [...STUDENT, ...STAFF, ...ADMIN]

// Kept in menu order. `screen` values are the ones App.jsx knows.
export const SCREENS = [
  { screen: 'grades', label: 'לוח ציונים', roles: STUDENT },
  { screen: 'profile', label: 'הפרופיל שלי', roles: ALL_ROLES },
  { screen: 'summary', label: 'סיכום חומר לימודי', roles: STUDENT },
  { screen: 'saved-summaries', label: 'סיכומים שמורים', roles: STUDENT },
  { screen: 'practice', label: 'תרגול וסימולציה', roles: STUDENT },
  { screen: 'suggestions', label: 'משוב על מטלות', roles: STUDENT },
  { screen: 'approved-feedback', label: 'ציון ומשוב מאושר', roles: STUDENT },
  { screen: 'assignments', label: 'מטלות קורס', roles: ALL_ROLES },
  { screen: 'quizzes', label: 'בחנים', roles: ALL_ROLES },
  { screen: 'course-analytics', label: 'ניתוח קורס', roles: ['lecturer'] },
  { screen: 'initial-review', label: 'בדיקה ראשונית', roles: STAFF },
  { screen: 'submissions', label: 'צפייה בהגשות', roles: STAFF },
  { screen: 'courses', label: 'נושאים וחומרי לימוד', roles: ALL_ROLES },
  { screen: 'feedback-review', label: 'אישור משוב AI', roles: STAFF },
  { screen: 'student-tasks', label: 'רשימת המשימות שלי', roles: STUDENT },
  { screen: 'course-materials', label: 'הורדת חומרי קורס', roles: STUDENT },
  { screen: 'notifications-settings', label: 'הגדרות התראות', roles: ALL_ROLES },
  { screen: 'user-import', label: 'ייבוא משתמשים', roles: ADMIN },
  { screen: 'user-blocking', label: 'חסימת משתמשים', roles: ADMIN },
  { screen: 'course-management', label: 'ניהול קורסים', roles: ADMIN },
]

/** The screens this role may open. An unknown or missing role gets none (never guess a role). */
export function screensFor(role) {
  return SCREENS.filter(item => item.roles.includes(role))
}

// Screens that are NOT open to every signed-in role: { screen: [roles] }.
export const SCREEN_ROLES = Object.fromEntries(
  SCREENS.filter(item => item.roles !== ALL_ROLES).map(item => [item.screen, item.roles]))
