// AB#281: the course screens while other parts of the system fail.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import CourseAssignmentsSection from './CourseAssignmentsSection.jsx'
import CoursesWorkspace from './CoursesWorkspace.jsx'

const TECHNICAL = /\b[45]\d\d\b|HTTP|fetch|Supabase|Error|undefined|null/

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

// backend-ai is always down here. `courses` answers for backend-courses.
function serve(courses) {
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (url.includes('/api/ai/')) throw new TypeError('Failed to fetch')
    return courses(url, options)
  }))
}

const session = { access_token: 'token', user: { id: 'u1', role: 'student' } }
const COURSES = [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'student' }]
const content = async url => Response.json(url.endsWith('/mine') ? COURSES : url.endsWith('/topics')
  ? [{ id: 't1', title: 'מבוא' }]
  : [{ id: 'm1', topic_id: 't1', title: 'מצגת ראשונה', file_name: 'intro.pdf' }])

const lecturer = { access_token: 'token', user: { id: 'u2', role: 'lecturer' } }
// Reading works; `save` answers the publishing request.
const assignmentsService = save => async (url, options) => {
  if (options?.method === 'POST') return save(url, options)
  return Response.json(url.endsWith('/mine') ? [{ ...COURSES[0], role: 'lecturer' }] : [])
}

async function publish() {
  await screen.findByLabelText('כותרת המטלה')
  const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
  fill('כותרת המטלה', 'מטלה ראשונה')
  fill('הנחיות', 'לפתור')
  fill('מועד הגשה', '2027-01-20T14:00')
  fireEvent.click(screen.getByRole('button', { name: 'פרסום מטלה' }))
}

it('shows course materials while backend-ai is down, and does not depend on it', async () => {
  serve(content)
  render(<CoursesWorkspace session={session} />)
  expect(await screen.findByText(/מצגת ראשונה/)).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(fetch.mock.calls.some(([url]) => url.includes('/api/ai/'))).toBe(false)
})

it.each([
  ['a server failure', async () => Response.json({ detail: 'Failed to fetch topics from Supabase' }, { status: 502 })],
  ['a lost connection', async () => { throw new TypeError('Failed to fetch') }],
  ['a timeout', async () => { throw new DOMException('signal timed out', 'TimeoutError') }],
])('explains %s in Hebrew without technical details', async (_name, failure) => {
  serve(failure)
  const { container } = render(<CoursesWorkspace session={session} />)
  expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
  expect(container).not.toHaveTextContent(TECHNICAL)
})

it('publishes an assignment while backend-ai is down', async () => {
  serve(assignmentsService(async (_url, options) =>
    Response.json({ ...JSON.parse(options.body), id: 'a1', course_id: 'course-1' }, { status: 201 })))
  render(<CourseAssignmentsSection session={lecturer} />)
  await publish()
  expect(await screen.findByText('המטלה פורסמה בהצלחה.')).toBeVisible()
})

it('keeps the form and does not claim success when the connection is lost while publishing', async () => {
  serve(assignmentsService(async () => { throw new TypeError('Failed to fetch') }))
  render(<CourseAssignmentsSection session={lecturer} />)
  await publish()
  expect(await screen.findByRole('alert')).toHaveTextContent('לא התקבל אישור שהפעולה נשמרה')
  expect(screen.queryByText('המטלה פורסמה בהצלחה.')).toBeNull()
  expect(screen.getByLabelText('כותרת המטלה')).toHaveValue('מטלה ראשונה')
  expect(screen.getByText('עדיין לא פורסמו מטלות בקורס זה.')).toBeVisible()
})

// Reads work, and every write gets the given answer.
async function openAsLecturer(writeAnswer) {
  const courses = [{ ...COURSES[0], role: 'lecturer' }]
  serve(async (url, options) => {
    if (options?.method) return writeAnswer()
    return url.endsWith('/mine') ? Response.json(courses) : content(url)
  })
  const view = render(<CoursesWorkspace session={{ ...session, user: { id: 'u2', role: 'lecturer' } }} />)
  await screen.findByText('שיוך חומר לנושא')
  return view
}

function createTopic() {
  fireEvent.change(screen.getByPlaceholderText('שם הנושא'), { target: { value: 'נושא חדש' } })
  fireEvent.click(screen.getByRole('button', { name: 'צור נושא' }))
}

it('keeps the topic title when the answer to creating it is cut off', async () => {
  await openAsLecturer(() => new Response('{', { status: 201 }))
  createTopic()
  expect(await screen.findByRole('alert')).toHaveTextContent('לא התקבל אישור שהפעולה נשמרה')
  expect(screen.getByPlaceholderText('שם הנושא')).toHaveValue('נושא חדש')
})

it('does not claim that a material was assigned when the answer is cut off', async () => {
  await openAsLecturer(() => new Response('{', { status: 200 }))
  fireEvent.click(await screen.findByRole('button', { name: 'שמור שיוך' }))
  // Choosing the topic is required before saving.
  expect(await screen.findByRole('alert')).toHaveTextContent('חובה לבחור נושא לחומר')
  const row = screen.getByRole('button', { name: 'שמור שיוך' }).closest('li')
  fireEvent.change(row.querySelector('select'), { target: { value: 't1' } })
  fireEvent.click(screen.getByRole('button', { name: 'שמור שיוך' }))
  await waitFor(() =>
    expect(screen.getByRole('alert')).toHaveTextContent('לא התקבל אישור שהפעולה נשמרה'))
  expect(screen.queryByText('השיוך נשמר בהצלחה')).toBeNull()
  expect(row.querySelector('select')).toHaveValue('t1')
})

it('shows no technical text when the server mixes it with Hebrew', async () => {
  const { container } = await openAsLecturer(() => Response.json(
    { detail: 'שגיאה: SELECT * FROM course_topics failed, Supabase HTTP 409' }, { status: 400 }))
  createTopic()
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לבצע את הפעולה')
  expect(container).not.toHaveTextContent(TECHNICAL)
  expect(container).not.toHaveTextContent('SELECT')
})

it('replaces a crashed course screen with a Hebrew message', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  serve(async url => Response.json(url.endsWith('/mine') ? COURSES : [null])) // a broken row that cannot be displayed
  const { container } = render(<CoursesWorkspace session={session} />)
  expect(await screen.findByText(/אירעה תקלה בהצגת המסך/)).toBeVisible()
  expect(container).not.toHaveTextContent(TECHNICAL)
})
