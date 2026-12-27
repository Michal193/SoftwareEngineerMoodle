import { act, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import StudentSuggestions from './StudentSuggestions.jsx'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('shows published feedback for the signed-in account', async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json([{
    id: 1,
    assignment_id: 'A1',
    submission_id: 'S1',
    section: 'הנמקה',
    suggestion_text: 'כדאי להוסיף דוגמה קצרה.',
  }]))
  vi.stubGlobal('fetch', fetcher)
  render(<StudentSuggestions session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  expect(await screen.findByText('כדאי להוסיף דוגמה קצרה.')).toBeVisible()
  expect(screen.getByText('מטלה A1 · הגשה S1')).toBeVisible()
  expect(fetcher.mock.calls[0][1].headers.Authorization).toBe('Bearer student')
})

it('states that no feedback was published when there are no visible suggestions', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json([])))
  render(<StudentSuggestions session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  expect(await screen.findByText(/טרם פורסם משוב להצגה/)).toBeVisible()
})

it('groups suggestions by submission and by assignment section', async () => {
  const row = (id, section, text) => ({
    id, assignment_id: 'A1', submission_id: 'S1', section, suggestion_text: text,
  })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json([
    row(1, 'Intro', 'first'), row(2, 'Code', 'second'), row(3, 'Intro', 'third'), row(4, null, 'fourth'),
  ])))
  render(<StudentSuggestions session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  expect(await screen.findByText('first')).toBeVisible()
  expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(1)
  expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(3)
  const intro = screen.getByRole('heading', { name: 'Intro' }).closest('article')
  expect(intro).toHaveTextContent('first')
  expect(intro).toHaveTextContent('third')
  expect(intro).not.toHaveTextContent('second')
})

const published = { id: 1, assignment_id: 'A1', submission_id: 'S1', section: null, suggestion_text: 'late' }
const tick = () => act(() => vi.advanceTimersByTimeAsync(30_000))

function renderWithTimers(fetcher, onSessionExpired = vi.fn()) {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.stubGlobal('fetch', fetcher)
  return render(<StudentSuggestions session={{ access_token: 'student' }} onSessionExpired={onSessionExpired} />)
}

it('shows suggestions published after the page was opened, and stops after leaving', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json([]))
    .mockImplementation(async () => Response.json([published]))
  const view = renderWithTimers(fetcher)
  expect(await screen.findByText(/טרם פורסם משוב להצגה/)).toBeVisible()
  await tick()
  expect(await screen.findByText('late')).toBeVisible()
  view.unmount()
  const calls = fetcher.mock.calls.length
  await tick()
  expect(fetcher).toHaveBeenCalledTimes(calls)
})

it('keeps the feedback on screen when a refresh fails', async () => {
  renderWithTimers(vi.fn()
    .mockResolvedValueOnce(Response.json([published]))
    .mockRejectedValue(new Error('offline')))
  expect(await screen.findByText('late')).toBeVisible()
  await tick()
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לרענן')
  expect(screen.getByText('late')).toBeVisible()
})

it('ends the session when a refresh is unauthorized', async () => {
  const expired = vi.fn()
  renderWithTimers(vi.fn()
    .mockResolvedValueOnce(Response.json([]))
    .mockResolvedValue(new Response(null, { status: 401 })), expired)
  expect(await screen.findByText(/טרם פורסם/)).toBeVisible()
  await tick()
  expect(expired).toHaveBeenCalled()
})
