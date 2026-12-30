import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SecurityLogTable from './SecurityLogTable.jsx'
import { fetchSecurityLog } from './securityLogApi.js'

const SESSION = { access_token: 'admin-token', user: { id: 'admin-1', role: 'admin' } }

const row = (id, overrides = {}) => ({
  id, created_at: '2026-12-23T10:00:00+00:00', tag: 'SECURITY', user_id: null,
  status_code: 401, attempted_url: `/api/core/admin/ping-${id}`, http_method: 'GET', ...overrides,
})

const reply = (status, body) => ({
  ok: status >= 200 && status < 300, status, json: async () => body,
})

describe('SecurityLogTable (#259)', () => {
  it('asks for the log with the admin token and shows each field of each row', async () => {
    const fetcher = vi.fn().mockResolvedValue(reply(200, {
      rows: [row(2, { user_id: 'user-uuid-7', status_code: 403, http_method: 'POST' }), row(1)],
      next_before: null,
    }))
    render(<SecurityLogTable session={SESSION} fetcher={fetcher} />)

    expect(screen.getByRole('status')).toHaveTextContent('טוען')
    const table = await screen.findByRole('table')
    const [url, options] = fetcher.mock.calls[0]
    expect(url).toMatch(/\/api\/core\/security-log\?limit=50$/)
    expect(options.headers.Authorization).toBe('Bearer admin-token')

    const body = within(table).getAllByRole('row').slice(1)
    expect(body).toHaveLength(2)
    expect(within(body[0]).getByText('user-uuid-7')).toBeInTheDocument()
    expect(within(body[0]).getByText('403')).toBeInTheDocument()
    expect(within(body[0]).getByText('POST')).toBeInTheDocument()
    expect(within(body[0]).getByText('/api/core/admin/ping-2')).toBeInTheDocument()
    expect(within(body[1]).getByText('אנונימי / לא מאומת')).toBeInTheDocument()   // user_id NULL
    expect(within(body[1]).getAllByText('SECURITY').length).toBe(1)
    expect(screen.queryByRole('button', { name: /ישנות/ })).not.toBeInTheDocument()
  })

  it('shows an empty state when nothing was blocked', async () => {
    render(<SecurityLogTable session={SESSION} fetcher={vi.fn().mockResolvedValue(reply(200, { rows: [], next_before: null }))} />)
    expect(await screen.findByText('לא נרשמו ניסיונות גישה חסומים.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('loads older rows with the next_before cursor and appends them', async () => {
    const fetcher = vi.fn()
      .mockResolvedValueOnce(reply(200, { rows: [row(5), row(4)], next_before: 4 }))
      .mockResolvedValueOnce(reply(200, { rows: [row(3)], next_before: null }))
    render(<SecurityLogTable session={SESSION} fetcher={fetcher} />)
    fireEvent.click(await screen.findByRole('button', { name: 'טעינת רשומות ישנות יותר' }))
    await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(4))   // header + 3
    expect(fetcher.mock.calls[1][0]).toMatch(/limit=50&before=4$/)
    expect(screen.queryByRole('button', { name: /ישנות/ })).not.toBeInTheDocument()
  })

  it('can go on to older rows when the newest ones hold no blocked access', async () => {
    const fetcher = vi.fn()
      .mockResolvedValueOnce(reply(200, { rows: [], next_before: 40 }))
      .mockResolvedValueOnce(reply(200, { rows: [row(1)], next_before: null }))
    render(<SecurityLogTable session={SESSION} fetcher={fetcher} />)
    fireEvent.click(await screen.findByRole('button', { name: 'טעינת רשומות ישנות יותר' }))
    expect(await screen.findByRole('table')).toBeInTheDocument()
  })

  it('filters by status code from the first page, and keeps the filter while paging', async () => {
    const fetcher = vi.fn()
      .mockResolvedValueOnce(reply(200, { rows: [row(5)], next_before: null }))
      .mockResolvedValueOnce(reply(200, { rows: [row(4, { status_code: 403 })], next_before: 4 }))
      .mockResolvedValueOnce(reply(200, { rows: [row(3, { status_code: 403 })], next_before: null }))
    render(<SecurityLogTable session={SESSION} fetcher={fetcher} />)
    await screen.findByRole('table')
    fireEvent.change(screen.getByLabelText(/סינון לפי קוד/), { target: { value: '403' } })
    fireEvent.click(await screen.findByRole('button', { name: 'טעינת רשומות ישנות יותר' }))
    await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(3))   // header + 2, the 401 is gone
    expect(fetcher.mock.calls[1][0]).toMatch(/limit=50&status_code=403$/)
    expect(fetcher.mock.calls[2][0]).toMatch(/limit=50&before=4&status_code=403$/)
  })

  it('shows a clear message to a user the server refuses (403) and does not leak rows', async () => {
    render(<SecurityLogTable session={SESSION} fetcher={vi.fn().mockResolvedValue(reply(403, {}))} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('רק מנהלת מערכת פעילה')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('hands an expired session (401) to the app instead of showing an error', async () => {
    const onSessionExpired = vi.fn()
    render(<SecurityLogTable session={SESSION} onSessionExpired={onSessionExpired}
      fetcher={vi.fn().mockResolvedValue(reply(401, {}))} />)
    await waitFor(() => expect(onSessionExpired).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows an error with a working retry when the server is down', async () => {
    const fetcher = vi.fn()
      .mockRejectedValueOnce(new TypeError('network down'))
      .mockResolvedValueOnce(reply(200, { rows: [row(1)], next_before: null }))
    render(<SecurityLogTable session={SESSION} fetcher={fetcher} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('אינו זמין כרגע')
    fireEvent.click(screen.getByRole('button', { name: 'נסו שוב' }))
    expect(await screen.findByRole('table')).toBeInTheDocument()
  })

  it('treats an unexpected answer shape as unavailable', async () => {
    render(<SecurityLogTable session={SESSION} fetcher={vi.fn().mockResolvedValue(reply(200, { nope: true }))} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('אינו זמין כרגע')
  })

  it('shows hostile text from the log as plain text, never as markup', async () => {
    const evil = '/<img src=x onerror=alert(1)>'
    render(<SecurityLogTable session={SESSION} fetcher={vi.fn().mockResolvedValue(reply(200, {
      rows: [row(1, { attempted_url: evil })], next_before: null }))} />)
    expect(await screen.findByText(evil)).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
  })
})

describe('fetchSecurityLog', () => {
  it('keeps only the known fields and a numeric cursor', async () => {
    const fetcher = vi.fn().mockResolvedValue(reply(200, {
      rows: [{ ...row(1), secret: 'x' }], next_before: 'abc' }))
    const page = await fetchSecurityLog('http://core', 't', { fetcher })
    expect(Object.keys(page.rows[0])).toEqual(
      ['id', 'created_at', 'tag', 'user_id', 'status_code', 'attempted_url', 'http_method'])
    expect(page.nextBefore).toBeNull()
  })
})
