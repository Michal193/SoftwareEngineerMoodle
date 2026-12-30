import { fireEvent, render, screen } from '@testing-library/react'
import ProtectedRoute, { SCREEN_ROLES } from './ProtectedRoute.jsx'

const sessionFor = role => ({ user: { id: 'u1', username: 'tester', role } })
const show = (role, name, onHome = () => {}) => render(
  <ProtectedRoute session={sessionFor(role)} screen={name} onHome={onHome}>
    <p>secret content</p>
  </ProtectedRoute>)

describe('ProtectedRoute (#249)', () => {
  it('shows the 403 page when the role may not open the screen', () => {
    show('lecturer', 'grades')
    expect(screen.getByRole('heading', { name: /403/ })).toBeInTheDocument()
    expect(screen.queryByText('secret content')).not.toBeInTheDocument()
  })

  const studentScreens = Object.keys(SCREEN_ROLES).filter(name => SCREEN_ROLES[name].includes('student'))

  it.each(['student', 'admin'])('blocks %s from the initial review screen', role => {
    show(role, 'initial-review')
    expect(screen.getByRole('heading', { name: /403/ })).toBeInTheDocument()
    expect(screen.queryByText('secret content')).not.toBeInTheDocument()
  })

  it('blocks a student from the feedback review screen', () => {
    show('student', 'feedback-review')
    expect(screen.getByRole('heading', { name: /403/ })).toBeInTheDocument()
    expect(screen.queryByText('secret content')).not.toBeInTheDocument()
  })

  it.each(['lecturer', 'teaching_assistant'])('lets %s open the initial review screen', role => {
    show(role, 'initial-review')
    expect(screen.getByText('secret content')).toBeInTheDocument()
  })

  it.each(['lecturer', 'teaching_assistant'])('lets %s open the feedback review screen', role => {
    show(role, 'feedback-review')
    expect(screen.getByText('secret content')).toBeInTheDocument()
  })

  it.each(studentScreens)('lets a student open %s', name => {
    show('student', name)
    expect(screen.getByText('secret content')).toBeInTheDocument()
  })

  it('lets only an admin open the security log (#259)', () => {
    expect(SCREEN_ROLES['security-log']).toEqual(['admin'])
    show('admin', 'security-log')
    expect(screen.getByText('secret content')).toBeInTheDocument()
  })

  it.each(['student', 'lecturer', 'teaching_assistant'])('blocks %s from the security log (#259)', role => {
    show(role, 'security-log')
    expect(screen.getByRole('alert')).toHaveTextContent('אין לך הרשאה')
    expect(screen.queryByText('secret content')).not.toBeInTheDocument()
  })

  it.each(['lecturer', 'teaching_assistant', 'admin'])('blocks %s from student-tasks', role => {
    show(role, 'student-tasks')
    expect(screen.getByRole('alert')).toHaveTextContent('אין לך הרשאה')
  })

  it('lets every role open a screen that has no restriction', () => {
    show('admin', 'profile')
    expect(screen.getByText('secret content')).toBeInTheDocument()
  })

  it('the 403 page has a way back home', () => {
    const onHome = vi.fn()
    show('admin', 'practice', onHome)
    fireEvent.click(screen.getByRole('button', { name: 'חזרה לעמוד הבית' }))
    expect(onHome).toHaveBeenCalledTimes(1)
  })
})
