import { render, screen } from '@testing-library/react'
import RoleDashboard, { ROLE_DASHBOARDS } from './RoleDashboard.jsx'

const sessionFor = role => ({ user: { id: 'u1', username: 'tester', role } })

describe('RoleDashboard (#238)', () => {
  it.each(Object.keys(ROLE_DASHBOARDS))('shows the %s dashboard', role => {
    render(<RoleDashboard session={sessionFor(role)} onNavigate={() => {}} onSignOut={() => {}} />)
    expect(screen.getByRole('heading', { name: ROLE_DASHBOARDS[role].title })).toBeInTheDocument()
  })

  it('lists grades only for a student, not for a lecturer', () => {
    const { unmount } = render(
      <RoleDashboard session={sessionFor('student')} onNavigate={() => {}} onSignOut={() => {}} />)
    expect(screen.getByRole('button', { name: 'מעבר אל לוח ציונים' })).toBeInTheDocument()
    unmount()
    render(<RoleDashboard session={sessionFor('lecturer')} onNavigate={() => {}} onSignOut={() => {}} />)
    expect(screen.queryByRole('button', { name: 'מעבר אל לוח ציונים' })).not.toBeInTheDocument()
  })

  it.each([['lecturer', true], ['teaching_assistant', true], ['admin', false], ['student', false]])(
    'offers the initial review to %s: %s', (role, offered) => {
      render(<RoleDashboard session={sessionFor(role)} onNavigate={() => {}} onSignOut={() => {}} />)
      expect(Boolean(screen.queryByRole('button', { name: 'מעבר אל בדיקה ראשונית' }))).toBe(offered)
    })

  it('shows an error and no menu for an unknown role', () => {
    render(<RoleDashboard session={sessionFor('hacker')} onNavigate={() => {}} onSignOut={() => {}} />)
    expect(screen.getByRole('alert')).toHaveTextContent('לא זוהה תפקיד')
    expect(screen.queryByRole('button', { name: 'מעבר אל הפרופיל שלי' })).not.toBeInTheDocument()
  })
})
