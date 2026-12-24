import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AISummary from './AISummary.jsx'

afterEach(() => vi.unstubAllGlobals())

function select(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

async function generateDemo(fetcher) {
  fetcher.mockResolvedValueOnce(Response.json({ summary: 'תוכן לסיכום' }))
  vi.stubGlobal('fetch', fetcher)
  render(<AISummary session={{ access_token: 'student' }} />)
  select(/בחירת קורס/, '1')
  select(/בחירת חומר לימודי/, '101')
  select(/רמת פירוט/, 'short')
  fireEvent.click(screen.getByRole('button', { name: 'יצירת סיכום' }))
  return screen.findByRole('button', { name: 'שמירת סיכום' })
}

it('keeps the original references and blocks duplicate saves and generation while saving', async () => {
  const fetcher = vi.fn()
  const save = await generateDemo(fetcher)
  expect(fetcher.mock.calls[0][1].headers.Authorization).toBe('Bearer student')
  select(/בחירת קורס/, '2')
  select(/בחירת חומר לימודי/, '201')
  select(/רמת פירוט/, 'detailed')
  const generate = screen.getByRole('button', { name: 'יצירת סיכום' })
  expect(generate).toBeEnabled()

  let finish
  fetcher.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  act(() => {
    fireEvent.click(save)
    fireEvent.click(save)
  })
  expect(save).toBeDisabled()
  expect(generate).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent('שומר סיכום')
  expect(screen.queryByText('הסיכום נשמר בהצלחה.')).not.toBeInTheDocument()
  fireEvent.click(generate)
  expect(fetcher).toHaveBeenCalledTimes(2)

  const body = JSON.parse(fetcher.mock.calls[1][1].body)
  expect(body).toEqual({
    id: expect.any(String),
    course_id: '1',
    material_id: '101',
    detail_level: 'short',
    summary: 'תוכן לסיכום',
  })
  await act(async () => finish(Response.json({ id: body.id }, { status: 201 })))
  expect(screen.getByRole('status')).toHaveTextContent('הסיכום נשמר בהצלחה.')
  expect(generate).toBeEnabled()
})

it.each([{}, { id: null }, { id: 'a5cb91c9-847f-46ab-9ade-d3ba2e00cdf1' }])(
  'does not confirm a save when the 201 response has an unexpected ID (%j)',
  async body => {
    const fetcher = vi.fn()
    const save = await generateDemo(fetcher)
    fetcher.mockResolvedValueOnce(Response.json(body, { status: 201 }))
    fireEvent.click(save)
    expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לשמור')
    expect(screen.queryByText('הסיכום נשמר בהצלחה.')).not.toBeInTheDocument()
    expect(save).toBeEnabled()
  }
)

it('keeps the summary visible and allows retry after a network failure', async () => {
  const fetcher = vi.fn()
  const save = await generateDemo(fetcher)
  fetcher.mockRejectedValueOnce(new TypeError('Network failure'))
  fireEvent.click(save)
  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לשמור')
  expect(screen.getByText('תוכן לסיכום')).toBeVisible()
  expect(save).toBeEnabled()

  fetcher.mockImplementationOnce(async (_url, options) =>
    Response.json({ id: JSON.parse(options.body).id }, { status: 201 })
  )
  fireEvent.click(save)
  expect(await screen.findByText('הסיכום נשמר בהצלחה.')).toBeVisible()
})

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
