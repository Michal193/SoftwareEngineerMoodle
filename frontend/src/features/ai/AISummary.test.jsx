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

it('retains one save ID when retrying a failed request for the same summary', async () => {
  let lastBody
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json({ summary: 'תוכן שמור' }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockImplementationOnce((url, options) => {
      lastBody = JSON.parse(options.body)
      return Promise.resolve(Response.json({ id: lastBody.id }, { status: 201 }))
    })
  vi.stubGlobal('fetch', fetcher)
  render(<AISummary session={{ access_token: 'student' }} />)
  select(/בחירת קורס/, '1')
  select(/בחירת חומר לימודי/, '101')
  select(/רמת פירוט/, 'short')
  fireEvent.click(screen.getByRole('button', { name: 'יצירת סיכום' }))
  const save = await screen.findByRole('button', { name: 'שמירת סיכום' })
  fireEvent.click(save)
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לשמור')
  expect(screen.getByText('תוכן שמור')).toBeVisible()
  fireEvent.click(save)
  expect(await screen.findByText('הסיכום נשמר בהצלחה.')).toBeVisible()
  expect(lastBody).toEqual(JSON.parse(fetcher.mock.calls[1][1].body))
  expect(fetcher.mock.calls[2][1].headers.Authorization).toBe('Bearer student')
})
