import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AISummary from './AISummary.jsx'

afterEach(() => vi.unstubAllGlobals())

function select(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

it('sends the selected detail level and preserves the previous result after a failed regeneration', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json({ summary: 'סיכום ראשון' }))
    .mockResolvedValueOnce(new Response(null, { status: 504 }))
    .mockResolvedValueOnce(Response.json({ summary: 'סיכום שני' }))
  vi.stubGlobal('fetch', fetcher)
  render(<AISummary />)
  select(/בחירת קורס/, '1')
  select(/בחירת חומר לימודי/, '101')
  select(/רמת פירוט/, 'short')
  const generate = screen.getByRole('button', { name: 'יצירת סיכום' })
  fireEvent.click(generate)
  expect(await screen.findByText('סיכום ראשון')).toBeVisible()
  expect(screen.getByRole('heading', { name: 'סיכום קצר' })).toBeVisible()
  expect(JSON.parse(fetcher.mock.calls[0][1].body).detail_level).toBe('short')

  select(/רמת פירוט/, 'detailed')
  fireEvent.click(generate)
  expect(await screen.findByRole('alert')).toHaveTextContent('ארכה זמן רב מדי')
  expect(screen.getByText('סיכום ראשון')).toBeVisible()
  expect(screen.getByRole('heading', { name: 'סיכום קצר' })).toBeVisible()
  fireEvent.click(generate)
  expect(await screen.findByText('סיכום שני')).toBeVisible()
  expect(screen.getByRole('heading', { name: 'סיכום מפורט' })).toBeVisible()
  expect(JSON.parse(fetcher.mock.calls[2][1].body).detail_level).toBe('detailed')
})
