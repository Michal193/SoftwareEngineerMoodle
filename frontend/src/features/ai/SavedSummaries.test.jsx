import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import SavedSummaries from './SavedSummaries.jsx'

const metadata = {
  id: 'saved-id',
  course_name: 'הנדסת תוכנה',
  material_name: 'מבוא',
  detail_level: 'short',
  created_at: '2026-12-01T08:00:00Z',
}

afterEach(() => vi.unstubAllGlobals())

it('loads metadata and reopens the saved summary using the signed-in session', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json([metadata]))
    .mockResolvedValueOnce(Response.json({ ...metadata, summary: 'הטקסט שנשמר' }))
    .mockResolvedValueOnce(Response.json([metadata]))
  vi.stubGlobal('fetch', fetcher)

  render(<SavedSummaries session={{ access_token: 'student-token' }} onSessionExpired={vi.fn()} />)
  fireEvent.click(await screen.findByRole('button', { name: 'הנדסת תוכנה / מבוא' }))
  expect(await screen.findByText('הטקסט שנשמר')).toBeVisible()
  expect(fetcher.mock.calls[1][0]).toMatch(/\/summaries\/saved-id$/)
  expect(fetcher.mock.calls[1][1].headers.Authorization).toBe('Bearer student-token')
  fireEvent.click(screen.getByRole('button', { name: 'חזרה לרשימה' }))
  expect(await screen.findByRole('button', { name: 'הנדסת תוכנה / מבוא' })).toBeVisible()
  expect(screen.queryByText('הטקסט שנשמר')).not.toBeInTheDocument()
})

it('offers retry after a read fails and does not report an empty list', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json([])))
  render(<SavedSummaries session={{ access_token: 'student-token' }} onSessionExpired={vi.fn()} />)
  expect(await screen.findByRole('alert')).toBeVisible()
  expect(screen.queryByText('אין סיכומים בעמוד הזה.')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
  expect(await screen.findByText('אין סיכומים בעמוד הזה.')).toBeVisible()
})
