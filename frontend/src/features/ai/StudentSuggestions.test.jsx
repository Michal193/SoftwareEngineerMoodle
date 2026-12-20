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
