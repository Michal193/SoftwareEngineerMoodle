// AB#281: what the AI screens show when backend-ai is down or does not answer.
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AIPractice from './AIPractice.jsx'
import AISummary from './AISummary.jsx'
import ApprovedFeedback from './ApprovedFeedback.jsx'
import FeedbackReview from './FeedbackReview.jsx'
import InitialReview from './InitialReview.jsx'
import StudentSuggestions from './StudentSuggestions.jsx'

const UNAVAILABLE = 'הפעולה לא זמינה כרגע. אפשר לנסות שוב מאוחר יותר.'
const session = { access_token: 'token' }
const ignore = () => {}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function openSummary() {
  render(<AISummary session={session} />)
  const select = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
  select(/בחירת קורס/, '1')
  select(/בחירת חומר לימודי/, '101')
  select(/רמת פירוט/, 'short')
  fireEvent.click(screen.getByRole('button', { name: 'יצירת סיכום' }))
}

function openInitialReview() {
  render(<InitialReview accessToken="token" />)
  fireEvent.change(screen.getByLabelText('מזהה הגשה'), { target: { value: 'demo-1' } })
  fireEvent.click(screen.getByRole('button', { name: 'הפעלת בדיקה ראשונית' }))
}

const openApproved = () => render(<ApprovedFeedback accessToken="token" />)
const openReview = () => render(<FeedbackReview accessToken="token" />)

const failures = {
  'does not run': async () => { throw new TypeError('Failed to fetch') },
  'answers with an error': async () => Response.json({ detail: 'HTTP 503' }, { status: 503 }),
}

it.each([
  ['summary', openSummary],
  ['initial review', openInitialReview],
  ['approved feedback', openApproved],
  ['feedback approval', openReview],
].flatMap(([name, open]) => Object.keys(failures).map(failure => [name, failure, open])))(
  'the %s screen says that the action is not available when the service %s', async (_name, failure, open) => {
    vi.stubGlobal('fetch', vi.fn(failures[failure]))
    open()
    expect(await screen.findByRole('alert')).toHaveTextContent(UNAVAILABLE)
  })

it.each([
  ['practice', 15000, 'לא ניתן לטעון את חומרי התרגול.',
    () => render(<AIPractice session={session} onSessionExpired={ignore} />)],
  ['assignment feedback', 20000, 'לא ניתן לטעון את המשוב כרגע.',
    () => render(<StudentSuggestions session={session} onSessionExpired={ignore} />)],
  ['approved feedback', 30000, UNAVAILABLE, openApproved],
  ['feedback approval', 30000, UNAVAILABLE, openReview],
])('the %s screen stops loading when the service does not answer', async (_name, limit, message, open) => {
  // The time limit passes immediately, so that the test does not wait for it.
  const timeout = vi.spyOn(AbortSignal, 'timeout').mockImplementation(() => {
    const controller = new AbortController()
    setTimeout(() => controller.abort(new DOMException('Timed out', 'TimeoutError')), 10)
    return controller.signal
  })
  vi.stubGlobal('fetch', vi.fn((_url, { signal }) => new Promise((_resolve, reject) =>
    signal.addEventListener('abort', () => reject(signal.reason)))))
  open()
  expect(screen.getByRole('status')).toHaveTextContent('טוען')
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByRole('status')).toBeNull()
  expect(timeout).toHaveBeenCalledWith(limit)
})
