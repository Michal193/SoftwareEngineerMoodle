// AB#262: the materials screen follows the signed-in user's real courses and roles.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import CoursesWorkspace from './CoursesWorkspace.jsx'

afterEach(() => vi.unstubAllGlobals())

const TITLES = { a: 'מבוא', b: 'אלגוריתמים' }

function open(role, courses, answer = () => undefined) {
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    const custom = await answer(url, options)
    if (custom) return custom
    if (url.endsWith('/mine')) return Response.json(courses)
    const id = url.split('/').at(-2)
    return Response.json(url.endsWith('/topics')
      ? [{ id: `t-${id}`, title: `נושא ${TITLES[id]}` }]
      : [{ id: `m-${id}`, topic_id: `t-${id}`, title: `מצגת ${id}`, file_name: 'x.pdf', created_at: '2026-12-01' }])
  }))
  return render(<CoursesWorkspace session={{ access_token: 'my-token', user: { id: 'u', role } }} />)
}
const course = (id, role) => ({ id, title: TITLES[id], role })
const createForm = () => screen.queryByRole('heading', { name: 'יצירת נושא חדש' })

it('sends the login token with every request', async () => {
  open('lecturer', [course('a', 'lecturer')])
  await screen.findByText(/מצגת a — x.pdf/)
  await waitFor(() => expect(fetch.mock.calls.length).toBe(5))
  for (const [, options] of fetch.mock.calls) {
    expect(options.headers.Authorization).toBe('Bearer my-token')
  }
})

it.each([
  ['lecturer', 'lecturer', true],
  ['teaching_assistant', 'teaching_assistant', true],
  ['student', 'student', false],
  ['lecturer', 'student', false],
  ['student', 'lecturer', false],
])('account role %s with course role %s: editing tools = %s', async (role, courseRole, visible) => {
  open(role, [course('a', courseRole)])
  await screen.findByRole('heading', { name: 'נושא מבוא' })
  expect(Boolean(createForm())).toBe(visible)
  expect(screen.queryByRole('button', { name: /מצב מרצה/ })).toBeNull()
})

it('follows the role of the selected course', async () => {
  open('lecturer', [course('a', 'lecturer'), course('b', 'student')])
  await screen.findByRole('heading', { name: 'נושא מבוא' })
  expect(createForm()).toBeVisible()
  fireEvent.change(screen.getByLabelText('קורס:'), { target: { value: 'b' } })
  expect(await screen.findByRole('heading', { name: 'נושא אלגוריתמים' })).toBeVisible()
  expect(createForm()).toBeNull()
})

it('ignores a late answer of a course that is no longer selected', async () => {
  let release
  let waiting = true
  open('student', [course('a', 'student'), course('b', 'student')], url => {
    if (url.includes('/a/') && waiting) return new Promise(resolve => {
      const previous = release
      release = () => { previous?.(); resolve(undefined) }
    })
  })
  fireEvent.change(await screen.findByLabelText('קורס:'), { target: { value: 'b' } })
  await screen.findByRole('heading', { name: 'נושא אלגוריתמים' })
  waiting = false
  release()
  await new Promise(resolve => setTimeout(resolve, 20))
  expect(screen.getByRole('heading', { name: 'נושא אלגוריתמים' })).toBeVisible()
  expect(screen.queryByRole('heading', { name: 'נושא מבוא' })).toBeNull()
})

it('explains when the user has no courses', async () => {
  open('student', [])
  expect(await screen.findByText('עדיין אין קורסים שמשויכים אלייך.')).toBeVisible()
  expect(screen.queryByText('אין נושאים בקורס.')).toBeNull()
})

it('can retry after the course list failed to load', async () => {
  let down = true
  open('student', [course('a', 'student')], () => (down ? Response.json({}, { status: 503 }) : undefined))
  expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
  down = false
  fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
  expect(await screen.findByRole('heading', { name: 'נושא מבוא' })).toBeVisible()
})

it('keeps the success message after an upload', async () => {
  open('lecturer', [course('a', 'lecturer')], (_url, { method }) => (method === 'POST'
    ? Response.json({ id: 'new', title: 'סיכום', file_name: 's.pdf', created_at: '2026-12-01' }, { status: 201 })
    : undefined))
  await screen.findByRole('option', { name: 'נושא מבוא', selected: true })
  fireEvent.change(screen.getByLabelText('שם חומר הלימוד:'), { target: { value: 'סיכום' } })
  fireEvent.change(screen.getByLabelText('בחירת קובץ:'), { target: { files: [new File(['x'], 's.pdf')] } })
  fireEvent.click(screen.getByRole('button', { name: 'העלאת חומר' }))
  await screen.findByText('החומר "סיכום" הועלה בהצלחה!')
  const count = fetch.mock.calls.length
  await waitFor(() => expect(fetch.mock.calls.length).toBeGreaterThanOrEqual(count))
  await new Promise(resolve => setTimeout(resolve, 20))
  expect(screen.getByText('החומר "סיכום" הועלה בהצלחה!')).toBeVisible()
})
