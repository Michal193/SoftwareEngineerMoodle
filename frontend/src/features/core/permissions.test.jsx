// AB#322 (US 94) and AB#324 (US 99): one list drives the menu, the dashboard and the 403 page.
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../../App.jsx'
import ProtectedRoute from './ProtectedRoute.jsx'
import { ROLE_DASHBOARDS } from './RoleDashboard.jsx'
import { ALL_ROLES, SCREENS, SCREEN_ROLES, screensFor } from './permissions.js'

// What each role must see, written out by hand so a mistake in the list fails here.
const EVERYONE = ['profile', 'assignments', 'quizzes', 'courses', 'notifications-settings']
const EXPECTED = {
  student: [...EVERYONE, 'grades', 'summary', 'saved-summaries', 'practice', 'suggestions',
    'approved-feedback', 'student-tasks', 'course-materials'],
  lecturer: [...EVERYONE, 'course-analytics', 'initial-review', 'submissions', 'feedback-review'],
  teaching_assistant: [...EVERYONE, 'initial-review', 'submissions', 'feedback-review'],
  admin: [...EVERYONE, 'user-import', 'user-blocking', 'course-management'],
}
const NOT_SCREENS = ['עמוד הבית', 'הדמיית התראת ציון (דמו)', 'בדיקת תשתית']

describe('permission list', () => {
  it.each(ALL_ROLES)('gives %s exactly the expected screens', role => {
    expect(screensFor(role).map(item => item.screen).sort()).toEqual([...EXPECTED[role]].sort())
  })

  it.each([undefined, null, '', 'superuser'])('gives no screen to the role %s', role => {
    expect(screensFor(role)).toEqual([])
  })

  it.each(['user-import', 'user-blocking', 'course-management', 'submissions', 'course-analytics', 'course-materials'])(
    '%s is restricted', name => { expect(SCREEN_ROLES[name]).toBeDefined() })
})

describe('403 page (AB#324)', () => {
  const pairs = ALL_ROLES.flatMap(role => SCREENS.map(item => [role, item.screen]))

  it.each(pairs)('%s opening %s', (role, name) => {
    render(<ProtectedRoute session={{ user: { role } }} screen={name} onHome={() => {}}><p>content</p></ProtectedRoute>)
    const allowed = EXPECTED[role].includes(name)
    expect(Boolean(screen.queryByText('content'))).toBe(allowed)
    expect(Boolean(screen.queryByRole('heading', { name: /403/ }))).toBe(!allowed)
  })
})

describe('menu in the real app (AB#322)', () => {
  let role
  beforeEach(() => {
    AbortSignal.any ??= signals => signals[0] // missing in jsdom 25
    vi.stubGlobal('fetch', vi.fn(async url => Response.json(String(url).endsWith('/auth/login') ? {
      access_token: 't', token_type: 'bearer', expires_in: 900, user: { id: 'u1', username: 'u@example.test', role },
    } : [])))
  })
  afterEach(() => vi.unstubAllGlobals())

  const menu = () => within(screen.getByRole('navigation', { name: 'ניווט ראשי' }))
    .getAllByRole('button').map(button => button.textContent)

  it('shows no protected screen before login', () => {
    render(<App />)
    expect(menu()).toEqual(['התחברות', 'הרשמה', 'בדיקת תשתית'])
  })

  it.each(ALL_ROLES)('matches the dashboard of %s', async name => {
    role = name
    render(<App />)
    fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: 'u@example.test' } })
    fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'pw' } })
    fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
    await screen.findByRole('heading', { name: ROLE_DASHBOARDS[name].title })
    const labels = SCREENS.filter(item => EXPECTED[name].includes(item.screen)).map(item => item.label)
    expect(menu().filter(label => !NOT_SCREENS.includes(label))).toEqual(labels)
    expect(ROLE_DASHBOARDS[name].items.map(([, label]) => label)).toEqual(labels)
  })
})
