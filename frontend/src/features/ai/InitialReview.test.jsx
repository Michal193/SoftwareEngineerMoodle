// Tests for InitialReview + initialReviewApi (tasks 144, 286). Run with: npm test (inside frontend/)
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import InitialReview from './InitialReview.jsx'
import { getAssignments } from '../courses/assignmentsApi.js'
import { getMyCourses } from '../courses/coursesApi.js'
import { fetchAssignmentSubmissions } from '../courses/submissionsApi.js'

vi.mock('../courses/coursesApi.js', () => ({ getMyCourses: vi.fn() }))
vi.mock('../courses/assignmentsApi.js', () => ({ getAssignments: vi.fn() }))
vi.mock('../courses/submissionsApi.js', () => ({ fetchAssignmentSubmissions: vi.fn() }))

const draft = { status: 'pending', feedbackText: 'good work', suggestedScore: 80 }
const ok = data => ({ ok: true, status: 201, json: async () => data })
const fail = status => ({ ok: false, status, json: async () => ({}) })
const button = () => screen.getByRole('button', { name: 'הפעלת בדיקה ראשונית' })

function stubFetch(response) {
  const fetchMock = vi.fn().mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function start(props = {}) {
  getMyCourses.mockResolvedValue([{ id: 'c1', title: 'Course', role: 'lecturer' }])
  getAssignments.mockResolvedValue([{ id: 'a1', title: 'Task' }])
  fetchAssignmentSubmissions.mockResolvedValue([{ id: 'sub-1', student_name: 'Student' }])
  render(<InitialReview accessToken="test-token" {...props} />)
  for (const [label, name, value] of [['קורס', 'Course', 'c1'], ['מטלה', 'Task', 'a1'], ['הגשה', 'Student', 'sub-1']]) {
    await screen.findByRole('option', { name })
    fireEvent.change(screen.getByLabelText(label), { target: { value } })
  }
  fireEvent.click(button())
}

afterEach(() => vi.unstubAllGlobals())

it('sends the choice to the analyze endpoint and shows the draft', async () => {
  const fetchMock = stubFetch(ok(draft))
  await start()

  expect(await screen.findByText('good work')).toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent('דורשת בדיקה ואישור')
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/ai\/submissions\/sub-1\/analyze$/)
  expect(options.headers.Authorization).toBe('Bearer test-token')
  expect(JSON.parse(options.body)).toEqual({ course_id: 'c1', assignment_id: 'a1' })
})

it('shows a processing indicator and blocks a second start', async () => {
  const fetchMock = vi.fn(() => new Promise(() => {}))
  vi.stubGlobal('fetch', fetchMock)
  await start()

  expect(screen.getByRole('progressbar')).toBeInTheDocument()
  expect(button()).toBeDisabled()
  fireEvent.submit(button().closest('form'))
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

it.each([
  [403, /אין לך הרשאה/],
  [409, /כבר קיימת/],
  [415, /אינו נתמך/],
  [502, /הפעולה לא זמינה כרגע/],
])('shows a clear message for status %i', async (status, message) => {
  stubFetch(fail(status))
  await start()

  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(button()).toBeEnabled()
})

it('tells the app when the session expired', async () => {
  stubFetch(fail(401))
  const onSessionExpired = vi.fn()
  await start({ onSessionExpired })

  await screen.findByRole('alert')
  expect(onSessionExpired).toHaveBeenCalledTimes(1)
})

it('does not report success for an unexpected answer', async () => {
  stubFetch(ok({}))
  await start()

  expect(await screen.findByRole('alert')).toHaveTextContent('הפעולה לא זמינה כרגע')
})
