import { render, screen } from '@testing-library/react'
import RoleDashboard, { ROLE_DASHBOARDS } from './RoleDashboard.jsx'
import PageDock from '../../components/PageDock.jsx'

const sessionFor = role => ({ user: { id: 'u1', username: 'tester', role } })

describe('RoleDashboard (#238)', () => {
  it.each(Object.keys(ROLE_DASHBOARDS))('shows the %s dashboard without duplicate controls', role => {
    render(<RoleDashboard session={sessionFor(role)}><p>תוכן</p></RoleDashboard>)
    expect(screen.getByRole('heading', { name: ROLE_DASHBOARDS[role].title })).toBeInTheDocument()
    expect(screen.getByText('תוכן')).toBeInTheDocument()
    expect(screen.queryAllByRole('button')).toHaveLength(0)
  })

  it.each([['student', true, false], ['lecturer', false, true], ['teaching_assistant', false, true], ['admin', false, false]])(
    'offers only the permitted navigation for %s', (role, grades, initialReview) => {
      render(<PageDock pages={ROLE_DASHBOARDS[role].items} activePage="login" onNavigate={() => {}} />)
      expect(Boolean(screen.queryByRole('button', { name: 'לוח ציונים' }))).toBe(grades)
      expect(Boolean(screen.queryByRole('button', { name: 'בדיקה ראשונית' }))).toBe(initialReview)
    },
  )

  it('shows an error and no menu for an unknown role', () => {
    render(<RoleDashboard session={sessionFor('hacker')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('לא זוהה תפקיד')
    expect(screen.queryAllByRole('button')).toHaveLength(0)
  })
})
