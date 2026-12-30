// Tests for ApprovedFeedback (task 159). Run with: npm test (inside frontend/)
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import ApprovedFeedback from './ApprovedFeedback.jsx'

const approved = {
  id: 1,
  assignment_id: 'a1',
  submission_id: 's1',
  feedback_text: 'עבודה טובה',
  score: 90,
  status: 'approved',
}

const ok = data => ({ ok: true, status: 200, json: async () => data })
const fail = status => ({ ok: false, status, json: async () => ({}) })

function stubFetch(...responses) {
  const fetchMock = vi.fn()
  responses.forEach(response => fetchMock.mockResolvedValueOnce(response))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

it('asks only for approved feedback with the user token and shows score and text', async () => {
  const fetchMock = stubFetch(ok([approved]))
  render(<ApprovedFeedback accessToken="test-token" />)

  expect(await screen.findByText('עבודה טובה')).toBeInTheDocument()
  expect(screen.getByText('ציון: 90')).toBeInTheDocument()
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/ai\/feedback\?status=approved$/)
  expect(options.headers.Authorization).toBe('Bearer test-token')
})

it('never shows feedback that was not approved, even if the server sends it', async () => {
  stubFetch(ok([
    { ...approved, id: 2, status: 'pending', feedback_text: 'טיוטה סודית' },
    { ...approved, id: 3, status: 'rejected', feedback_text: 'משוב שנדחה' },
  ]))
  render(<ApprovedFeedback accessToken="test-token" />)

  expect(await screen.findByText('עדיין אין משוב מאושר להצגה.')).toBeInTheDocument()
  expect(screen.queryByText('טיוטה סודית')).not.toBeInTheDocument()
  expect(screen.queryByText('משוב שנדחה')).not.toBeInTheDocument()
})

it('shows the feedback after a refresh once the lecturer approved it', async () => {
  stubFetch(ok([]), ok([approved]))
  render(<ApprovedFeedback accessToken="test-token" />)
  await screen.findByText('עדיין אין משוב מאושר להצגה.')

  fireEvent.click(screen.getByRole('button', { name: 'רענון' }))
  expect(await screen.findByText('עבודה טובה')).toBeInTheDocument()
})

it('shows an error when the server fails', async () => {
  stubFetch(fail(502))
  render(<ApprovedFeedback accessToken="test-token" />)

  expect(await screen.findByRole('alert')).toHaveTextContent('הפעולה לא זמינה כרגע')
  expect(screen.queryByText('עדיין אין משוב מאושר להצגה.')).not.toBeInTheDocument()
})

it('ends the session on 401', async () => {
  stubFetch(fail(401))
  const onSessionExpired = vi.fn()
  render(<ApprovedFeedback accessToken="old-token" onSessionExpired={onSessionExpired} />)

  await vi.waitFor(() => expect(onSessionExpired).toHaveBeenCalledTimes(1))
})
