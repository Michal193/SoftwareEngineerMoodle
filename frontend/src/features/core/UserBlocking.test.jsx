import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import UserBlocking from './UserBlocking.jsx'

const session = { access_token: 'admin-token', user: { id: 'admin-1', role: 'admin' } }
const noa = { id: 'u2', first_name: 'נועה', last_name: 'כהן', email: 'noa@example.test',
  national_id: '000000018', role: 'lecturer', status: 'active' }

afterEach(() => vi.unstubAllGlobals())

const json = (body, status = 200) => new Response(JSON.stringify(body), { status })

// Searches, waits for the table, and returns the fetch mock for more answers.
async function openTable(users) {
  const fetchMock = vi.fn().mockResolvedValueOnce(json({ users }))
  vi.stubGlobal('fetch', fetchMock)
  render(<UserBlocking session={session} />)
  fireEvent.change(screen.getByLabelText(/חיפוש/), { target: { value: 'noa' } })
  fireEvent.click(screen.getByText('חיפוש'))
  await screen.findByRole('table')
  return fetchMock
}
const click = name => fireEvent.click(screen.getByRole('button', { name }))

it.each([
  ['active', 'סימון כלא פעיל', 'inactive', 'לא פעיל', 'סימון כפעיל'],
  ['inactive', 'סימון כפעיל', 'active', 'פעיל', 'סימון כלא פעיל'],
  ['blocked', 'סימון כפעיל', 'active', 'פעיל', 'סימון כלא פעיל'], // value from before AB#247
])('changes an account that is %s after confirmation', async (from, button, to, label, nextButton) => {
  const fetchMock = await openTable([{ ...noa, status: from }])
  fetchMock.mockResolvedValueOnce(json({ user: { ...noa, status: to }, sessions_revoked: to === 'inactive' }))
  click(button)
  const dialog = screen.getByRole('dialog')
  expect(dialog).toHaveTextContent('נועה כהן')
  expect(dialog).toHaveTextContent('noa@example.test')
  if (to === 'inactive') expect(dialog).toHaveTextContent('מונע התחברות למערכת באופן מיידי')
  click('אישור')
  expect(await screen.findByRole('status')).toHaveTextContent(`סומן כ"${label}"`)
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(within(screen.getByRole('table')).getByText(label)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: nextButton })).toBeInTheDocument()
  const [url, options] = fetchMock.mock.calls[1]
  expect(url).toContain('/api/core/admin/users/u2/status')
  expect(options.method).toBe('PUT')
  expect(JSON.parse(options.body)).toEqual({ status: to })
  expect(options.headers.Authorization).toBe('Bearer admin-token')
})

it('does not call the server when the change is cancelled', async () => {
  const fetchMock = await openTable([noa])
  click('סימון כלא פעיל')
  expect(screen.getByRole('button', { name: 'ביטול' })).toHaveFocus()
  click('ביטול')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  click('סימון כלא פעיל')
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

it('sends one request on a double click and locks the window while saving', async () => {
  const fetchMock = await openTable([noa])
  let answer
  fetchMock.mockReturnValueOnce(new Promise(resolve => { answer = resolve }))
  click('סימון כלא פעיל')
  const confirm = screen.getByRole('button', { name: 'אישור' })
  fireEvent.click(confirm); fireEvent.click(confirm)
  expect(await screen.findByRole('button', { name: 'שומר…' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'ביטול' })).toBeDisabled()
  expect(within(screen.getByRole('table')).getByText('פעיל')).toBeInTheDocument() // not changed yet
  answer(json({ user: { ...noa, status: 'inactive' }, sessions_revoked: false }))
  await screen.findByRole('status')
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

it('keeps the table unchanged when the server fails', async () => {
  const fetchMock = await openTable([noa])
  fetchMock.mockResolvedValueOnce(json({ detail: 'פעולות מנהל אינן זמינות כרגע' }, 503))
  click('סימון כלא פעיל')
  click('אישור')
  expect(await screen.findByRole('alert')).toHaveTextContent('אינן זמינות')
  expect(within(screen.getByRole('table')).getByText('פעיל')).toBeInTheDocument()
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})

it('locks the button for the signed-in admin and for other admins', async () => {
  await openTable([{ ...noa, id: 'admin-1', role: 'admin' }, { ...noa, id: 'admin-2', role: 'admin' }])
  const buttons = screen.getAllByRole('button', { name: 'סימון כלא פעיל' })
  expect(buttons).toHaveLength(2)
  buttons.forEach(button => expect(button).toBeDisabled())
})

it('ends the session when the signed-in admin was deactivated', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ detail: { code: 'ACCOUNT_INACTIVE', message: 'x' } }, 403)))
  const onSessionExpired = vi.fn()
  render(<UserBlocking session={session} onSessionExpired={onSessionExpired} />)
  fireEvent.change(screen.getByLabelText(/חיפוש/), { target: { value: 'noa' } })
  fireEvent.click(screen.getByText('חיפוש'))
  await waitFor(() => expect(onSessionExpired).toHaveBeenCalled())
})
