import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import UserBlocking from './UserBlocking.jsx'

const session = { access_token: 'admin-token', user: { id: 'admin-1', role: 'admin' } }
const noa = { id: 'u2', first_name: 'נועה', last_name: 'כהן', email: 'noa@example.test',
  national_id: '000000018', role: 'student', status: 'active' }

afterEach(() => vi.unstubAllGlobals())

const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers })

it('searches and blocks a user after confirmation', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(json({ users: [noa] }))
    .mockResolvedValueOnce(json({ user: { ...noa, status: 'blocked' }, sessions_revoked: true }))
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('confirm', () => true)
  render(<UserBlocking session={session} />)
  fireEvent.change(screen.getByLabelText(/חיפוש/), { target: { value: 'noa' } })
  fireEvent.click(screen.getByText('חיפוש'))
  fireEvent.click(await screen.findByText('חסימה'))
  expect(await screen.findByRole('status')).toHaveTextContent('נחסמה')
  expect(screen.getByText('שחרור חסימה')).toBeInTheDocument()
  const [url, options] = fetchMock.mock.calls[1]
  expect(url).toContain('/api/core/admin/users/u2/status')
  expect(JSON.parse(options.body)).toEqual({ blocked: true })
  expect(options.headers.Authorization).toBe('Bearer admin-token')
})

it('ends the session when the admin herself was blocked', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ detail: 'x' }, 403, { 'X-Account-Status': 'blocked' })))
  const onSessionExpired = vi.fn()
  render(<UserBlocking session={session} onSessionExpired={onSessionExpired} />)
  fireEvent.change(screen.getByLabelText(/חיפוש/), { target: { value: 'noa' } })
  fireEvent.click(screen.getByText('חיפוש'))
  await vi.waitFor(() => expect(onSessionExpired).toHaveBeenCalled())
})
