// AB#277: the assignments screen follows the signed-in user's real courses and roles.
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import CourseAssignmentsSection from './CourseAssignmentsSection.jsx'

afterEach(() => vi.unstubAllGlobals())

const course = (id, role) => ({ id, title: `קורס ${id}`, role })
const saved = id => ({
  id: `saved-${id}`, course_id: id, title: `מטלה ${id}`, instructions: 'לקרוא', due_date: '2999-01-10T10:00:00Z',
})

function open(role, courses, answer = () => undefined) {
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    const custom = await answer(url, options)
    if (custom) return custom
    if (url.endsWith('/submissions/me')) return Response.json({ detail: 'x' }, { status: 404 })
    if (url.endsWith('/mine')) return Response.json(courses)
    const id = url.split('/').at(-2)
    if (options.method === 'POST') {
      return Response.json({ ...JSON.parse(options.body), id: 'new', course_id: id }, { status: 201 })
    }
    return Response.json([saved(id)])
  }))
  return render(<CourseAssignmentsSection session={{ access_token: 'my-token', user: { id: 'u', role } }} />)
}

const publishButton = () => screen.queryByRole('button', { name: 'פרסום מטלה' })
const published = () => within(screen.getByRole('region', { name: 'מטלות שפורסמו' }))
function fillAndPublish() {
  const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
  fill('כותרת המטלה', 'מטלה חדשה')
  fill('הנחיות', 'לפתור את התרגילים')
  fill('מועד הגשה', '2027-01-20T14:00')
  fireEvent.click(publishButton())
}

it.each([
  ['lecturer', 'lecturer', true],
  ['teaching_assistant', 'teaching_assistant', true],
  ['student', 'student', false],
  ['lecturer', 'student', false],
  ['student', 'lecturer', false],
])('account role %s with course role %s: can publish = %s', async (role, courseRole, visible) => {
  open(role, [course('a', courseRole)])
  expect(await screen.findByRole('heading', { name: 'מטלה a' })).toBeVisible()
  expect(Boolean(publishButton())).toBe(visible)
  expect(screen.queryByLabelText('תפקיד')).toBeNull()
  expect(screen.queryByLabelText('מזהה קורס')).toBeNull()
})

it('publishes with the login token and shows the new assignment', async () => {
  open('lecturer', [course('a', 'lecturer')])
  await screen.findByRole('heading', { name: 'מטלה a' })
  fillAndPublish()
  expect(await screen.findByText('המטלה פורסמה בהצלחה.')).toBeVisible()
  expect(published().getByRole('heading', { name: 'מטלה חדשה' })).toBeVisible()
  expect(fetch.mock.calls.length).toBe(3)
  for (const [, options] of fetch.mock.calls) {
    expect(options.headers.Authorization).toBe('Bearer my-token')
  }
})

it('shows a message for each missing field and sends nothing', async () => {
  open('lecturer', [course('a', 'lecturer')])
  await screen.findByRole('heading', { name: 'מטלה a' })
  fireEvent.click(publishButton())
  expect(await screen.findByText('יש להזין כותרת למטלה.')).toBeVisible()
  expect(screen.getByText('יש להזין הנחיות למטלה.')).toBeVisible()
  expect(screen.getByText('יש לבחור מועד הגשה.')).toBeVisible()
  expect(fetch.mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
})

it.each([
  [401, 'Lecturer authentication is required', 'לא ניתן לאמת את ההתחברות'],
  [403, 'Lecturer is not authorized for this course', 'אין לך הרשאה'],
  [404, 'הנושא המבוקש לא נמצא', 'הנושא המבוקש לא נמצא'],
  [503, 'Lecturer authentication is not configured', 'השירות אינו זמין כרגע'],
])('does not show an assignment that the server refused with %s', async (status, detail, message) => {
  open('lecturer', [course('a', 'lecturer')], (_url, { method }) =>
    (method === 'POST' ? Response.json({ detail }, { status }) : undefined))
  await screen.findByRole('heading', { name: 'מטלה a' })
  fillAndPublish()
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByRole('heading', { name: 'מטלה חדשה' })).toBeNull()
  expect(screen.getByLabelText('כותרת המטלה')).toHaveValue('מטלה חדשה')
})

it('follows the selected course and its role', async () => {
  open('lecturer', [course('a', 'lecturer'), course('b', 'student')])
  await screen.findByRole('heading', { name: 'מטלה a' })
  fireEvent.change(screen.getByLabelText('קורס:'), { target: { value: 'b' } })
  expect(await screen.findByRole('heading', { name: 'מטלה b' })).toBeVisible()
  expect(screen.queryByRole('heading', { name: 'מטלה a' })).toBeNull()
  expect(publishButton()).toBeNull()
})

it('ignores a late answer of a course that is no longer selected', async () => {
  let release
  open('student', [course('a', 'student'), course('b', 'student')], url =>
    (url.includes('/a/') ? new Promise(resolve => { release = resolve }) : undefined))
  fireEvent.change(await screen.findByLabelText('קורס:'), { target: { value: 'b' } })
  await screen.findByRole('heading', { name: 'מטלה b' })
  release(Response.json([saved('a')]))
  await new Promise(resolve => setTimeout(resolve, 20))
  expect(screen.getByRole('heading', { name: 'מטלה b' })).toBeVisible()
  expect(screen.queryByRole('heading', { name: 'מטלה a' })).toBeNull()
})

it('explains when the user has no courses', async () => {
  open('student', [])
  expect(await screen.findByText('עדיין אין קורסים שמשויכים אלייך.')).toBeVisible()
})

it('can retry after a failure, and does not claim that there are no assignments', async () => {
  let down = true
  open('student', [course('a', 'student')], url =>
    (down && url.endsWith('/assignments') ? Response.json({}, { status: 503 }) : undefined))
  expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
  expect(screen.queryByText('עדיין לא פורסמו מטלות בקורס זה.')).toBeNull()
  down = false
  fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
  expect(await screen.findByRole('heading', { name: 'מטלה a' })).toBeVisible()
})

it.each([
  ['student', true],
  ['lecturer', false],
])('course role %s: can submit = %s', async (role, visible) => {
  open(role, [course('a', role)])
  await screen.findByRole('heading', { name: 'מטלה a' })
  expect(Boolean(screen.queryByRole('button', { name: 'שליחת המטלה' }))).toBe(visible)
})

it('offers the guidelines file only for an assignment that has one', async () => {
  open('student', [course('a', 'student')], url => url.endsWith('/assignments') && Response.json([
    { ...saved('a'), guidelines_file_name: 'guidelines.pdf' },
    { ...saved('a'), id: 'without', title: 'בלי קובץ', guidelines_file_name: null },
  ]))
  await screen.findByRole('heading', { name: 'בלי קובץ' })
  expect(screen.getAllByRole('button', { name: 'הורדת הנחיות' })).toHaveLength(1)
})
