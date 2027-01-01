// Tests for FeedbackReview + feedbackApi (task 158). Run with: npm test (inside frontend/)
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import FeedbackReview from './FeedbackReview.jsx'

const draft = {
  id: 7,
  assignment_id: 'a1',
  submission_id: 's1',
  feedback_text: 'עבודה טובה',
  score: 80,
  status: 'pending',
}

const ok = data => ({ ok: true, status: 200, json: async () => data })
const fail = status => ({ ok: false, status, json: async () => ({}) })

function stubFetch(...responses) {
  const fetchMock = vi.fn()
  responses.forEach(response => fetchMock.mockResolvedValueOnce(response))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function openDraft() {
  render(<FeedbackReview accessToken="test-token" />)
  fireEvent.click(await screen.findByRole('button', { name: /הגשה s1/ }))
}

const click = name => fireEvent.click(screen.getByRole('button', { name }))
const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })

afterEach(() => vi.unstubAllGlobals())

it('loads the pending feedback with the user token and shows the draft', async () => {
  const fetchMock = stubFetch(ok([draft]))
  await openDraft()

  expect(screen.getByLabelText('טקסט המשוב')).toHaveValue('עבודה טובה')
  expect(screen.getByLabelText(/ציון/)).toHaveValue(80)
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/ai\/feedback\?status=pending$/)
  expect(options.headers.Authorization).toBe('Bearer test-token')
})

it('saves the edited text and score', async () => {
  const saved = { ...draft, feedback_text: 'מצוין', score: 92 }
  const fetchMock = stubFetch(ok([draft]), ok(saved))
  await openDraft()
  type('טקסט המשוב', 'מצוין')
  type(/ציון/, '92')
  click('שמירת שינויים')

  expect(await screen.findByText(/השינויים נשמרו/)).toBeInTheDocument()
  const [url, options] = fetchMock.mock.calls[1]
  expect(url).toMatch(/\/api\/ai\/feedback\/7$/)
  expect(options.method).toBe('PATCH')
  expect(JSON.parse(options.body)).toEqual({ feedback_text: 'מצוין', score: 92 })
})

it('publishes only after an explicit confirmation, saving what is on the screen first', async () => {
  const edited = { ...draft, score: 95 }
  const fetchMock = stubFetch(ok([draft]), ok(edited), ok({ ...edited, status: 'approved' }))
  await openDraft()
  type(/ציון/, '95')
  click('אישור')
  expect(fetchMock).toHaveBeenCalledTimes(1)

  click('כן, לאשר')
  expect(await screen.findByText('המשוב אושר.')).toBeInTheDocument()
  expect(fetchMock.mock.calls[1][1].method).toBe('PATCH')
  expect(fetchMock.mock.calls[2][0]).toMatch(/\/7\/approve$/)
  expect(screen.getByLabelText('טקסט המשוב')).toHaveAttribute('readonly')
  expect(screen.queryByRole('button', { name: 'אישור' })).not.toBeInTheDocument()
})

it('does not show the feedback as published when the approval fails', async () => {
  stubFetch(ok([draft]), ok(draft), fail(502))
  await openDraft()
  click('אישור')
  click('כן, לאשר')

  expect(await screen.findByRole('alert')).toHaveTextContent('הפעולה לא זמינה כרגע')
  expect(screen.queryByText('המשוב אושר.')).not.toBeInTheDocument()
  expect(screen.getByRole('heading', { name: /ממתין לאישור/ })).toBeInTheDocument()
})

it.each([
  ['טקסט המשוב', '   ', 'יש לכתוב טקסט משוב'],
  [/ציון/, '101', 'בין 0 ל-100'],
  [/ציון/, '-1', 'בין 0 ל-100'],
  [/ציון/, '', 'יש להזין ציון'],
])('does not send an invalid form (%s = "%s")', async (label, value, message) => {
  const fetchMock = stubFetch(ok([draft]))
  await openDraft()
  type(label, value)
  click('אישור')

  expect(screen.getByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByRole('button', { name: 'כן, לאשר' })).not.toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

it('rejects a draft', async () => {
  const fetchMock = stubFetch(ok([draft]), ok({ ...draft, status: 'rejected' }))
  await openDraft()
  click('דחייה')

  expect(await screen.findByText('המשוב נדחה.')).toBeInTheDocument()
  expect(fetchMock.mock.calls[1][0]).toMatch(/\/7\/reject$/)
})

it('tells a user without the staff role that she is not allowed', async () => {
  stubFetch(ok([draft]), fail(403))
  await openDraft()
  click('דחייה')

  expect(await screen.findByRole('alert')).toHaveTextContent('אין לך הרשאה לבצע את הפעולה הזאת.')
})

it('shows an error when the list cannot be loaded', async () => {
  stubFetch(fail(401))
  render(<FeedbackReview accessToken="expired" />)

  expect(await screen.findByRole('alert')).toHaveTextContent('להתחבר מחדש')
})
