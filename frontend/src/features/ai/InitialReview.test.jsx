// Tests for InitialReview + initialReviewApi (task 144). Run with: npm test (inside frontend/)
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import InitialReview from './InitialReview.jsx'

const ready = { submissionId: 'demo-1', fileName: 'answer.txt', characters: 44, status: 'ready' }
const ok = data => ({ ok: true, status: 200, json: async () => data })
const fail = status => ({ ok: false, status, json: async () => ({}) })

function stubFetch(response) {
  const fetchMock = vi.fn().mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const button = () => screen.getByRole('button', { name: 'הפעלת בדיקה ראשונית' })

function start(id, props = {}) {
  render(<InitialReview accessToken="test-token" {...props} />)
  fireEvent.change(screen.getByLabelText('מזהה הגשה'), { target: { value: id } })
  fireEvent.click(button())
}

afterEach(() => vi.unstubAllGlobals())

it('calls the prepare endpoint with the user token and shows the result', async () => {
  const fetchMock = stubFetch(ok(ready))
  start('demo-1')

  expect(await screen.findByText(/נקרא בהצלחה/)).toBeInTheDocument()
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/ai\/submissions\/demo-1\/prepare$/)
  expect(options.method).toBe('POST')
  expect(options.headers.Authorization).toBe('Bearer test-token')
})

it('shows a processing indicator and blocks a second start', () => {
  const fetchMock = vi.fn(() => new Promise(() => {}))
  vi.stubGlobal('fetch', fetchMock)
  start('demo-1')

  expect(screen.getByRole('progressbar')).toBeInTheDocument()
  // Only the file is prepared for now: the message must not claim an AI analysis.
  expect(screen.getByRole('status')).toHaveTextContent('מכינים את קובץ ההגשה')
  expect(screen.getByRole('status')).not.toHaveTextContent('מנתחים')
  expect(button()).toBeDisabled()
  fireEvent.submit(button().closest('form'))
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

it.each([
  [403, /אין לך הרשאה/],
  [404, /לא נמצאו/],
  [415, /אינו נתמך/],
  [422, /ריק/],
  [502, /הפעולה לא זמינה כרגע/],
])('shows a clear message for status %i', async (status, message) => {
  stubFetch(fail(status))
  start('demo-1')

  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
  expect(button()).toBeEnabled()
})

it('tells the app when the session expired', async () => {
  stubFetch(fail(401))
  const onSessionExpired = vi.fn()
  start('demo-1', { onSessionExpired })

  await screen.findByRole('alert')
  expect(onSessionExpired).toHaveBeenCalledTimes(1)
})

it('rejects an invalid ID without calling the server', () => {
  const fetchMock = stubFetch(ok(ready))
  start('../secret')

  expect(screen.getByRole('alert')).toHaveTextContent('מזהה ההגשה')
  expect(fetchMock).not.toHaveBeenCalled()
})

it('does not report success for an unexpected answer', async () => {
  stubFetch(ok({}))
  start('demo-1')

  expect(await screen.findByRole('alert')).toHaveTextContent('הפעולה לא זמינה כרגע')
})
