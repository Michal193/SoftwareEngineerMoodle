// Task 156 (US 85): user experience of the suggestions screen.
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import StudentSuggestions from './StudentSuggestions.jsx'

afterEach(() => vi.unstubAllGlobals())

const row = (id, submission = 'S1', section = null) => ({
  id, assignment_id: 'A1', submission_id: submission, section, suggestion_text: `suggestion ${id}`,
})

function open(fetcher, onSessionExpired = vi.fn()) {
  vi.stubGlobal('fetch', fetcher)
  render(<StudentSuggestions session={{ access_token: 'student' }} onSessionExpired={onSessionExpired} />)
}

it('shows a loading state until the answer arrives', () => {
  open(vi.fn(() => new Promise(() => {})))
  expect(screen.getByRole('status')).toHaveTextContent('טוען משוב')
})

it('shows an error and loads again after retry', async () => {
  open(vi.fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValue(Response.json([row(1)])))
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לטעון')
  fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
  expect(await screen.findByText('suggestion 1')).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})

it('treats an answer that is not a list as an error', async () => {
  open(vi.fn().mockResolvedValue(Response.json({ detail: 'oops' })))
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לטעון')
})

it('ends the session when the first load is unauthorized', async () => {
  const expired = vi.fn()
  open(vi.fn().mockResolvedValue(new Response(null, { status: 401 })), expired)
  await vi.waitFor(() => expect(expired).toHaveBeenCalled())
})

it('separates submissions and titles suggestions that have no section', async () => {
  open(vi.fn().mockResolvedValue(Response.json([row(1, 'S1', '   '), row(2, 'S2')])))
  expect(await screen.findByText('suggestion 1')).toBeVisible()
  expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(2)
  expect(screen.getAllByRole('heading', { level: 3, name: 'הערות כלליות' })).toHaveLength(2)
})

it('moves between pages of 25 suggestions', async () => {
  const many = Array.from({ length: 26 }, (_, index) => row(index + 1))
  const fetcher = vi.fn(async url => Response.json(url.includes('offset=25') ? [row(26)] : many))
  open(fetcher)
  expect(await screen.findByText('suggestion 25')).toBeVisible()
  expect(screen.queryByText('suggestion 26')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'העמוד הבא' }))
  expect(await screen.findByText('suggestion 26')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'העמוד הבא' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'העמוד הקודם' }))
  expect(await screen.findByText('suggestion 25')).toBeVisible()
})
