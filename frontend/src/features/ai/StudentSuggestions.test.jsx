import { render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import StudentSuggestions from './StudentSuggestions.jsx'

afterEach(() => vi.unstubAllGlobals())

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
  expect(await screen.findByText('טרם פורסם משוב להצגה.')).toBeVisible()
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
