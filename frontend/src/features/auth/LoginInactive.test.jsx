// AB#254: the login screen when the server answers ACCOUNT_INACTIVE (AB#245).
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import LoginForm from './LoginForm.jsx'
import { INACTIVE, INVALID_CREDENTIALS, UNAVAILABLE } from './login.js'

const session = { access_token: 'test-session', token_type: 'bearer', expires_in: 3600,
  user: { id: 'test-user', username: 'test@example.invalid', role: 'lecturer' } }
const json = (body, status = 200) => new Response(JSON.stringify(body), { status })
const inactive = () => json({ detail: { code: 'ACCOUNT_INACTIVE', message: 'server text' } }, 403)

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  // jsdom does not implement AbortSignal.any. The network itself is mocked.
  vi.stubGlobal('AbortSignal', { any: signals => signals[0], timeout: () => new AbortController().signal })
})
afterEach(() => vi.unstubAllGlobals())

function submit() {
  fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: 'test@example.invalid' } })
  fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'fixture-only' } })
  fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
}

it('explains that the account is inactive, stays on the form, and allows another account', async () => {
  fetch.mockResolvedValueOnce(inactive()).mockResolvedValueOnce(json(session))
  const onLogin = vi.fn()
  render(<LoginForm onLogin={onLogin} />)
  submit()
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent(INACTIVE)
  expect(alert).not.toHaveTextContent('ACCOUNT_INACTIVE')
  expect(onLogin).not.toHaveBeenCalled()
  expect(screen.getByLabelText('סיסמה')).toHaveValue('')
  await waitFor(() => expect(screen.getByLabelText('שם משתמש')).toBeEnabled())
  submit()
  await waitFor(() => expect(onLogin).toHaveBeenCalledWith(session))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it.each([
  ['a wrong password', () => Promise.resolve(json({ detail: 'x' }, 401)), INVALID_CREDENTIALS],
  ['a 403 with no known code', () => Promise.resolve(json({}, 403)), INVALID_CREDENTIALS],
  ['a network failure', () => Promise.reject(new Error('private')), UNAVAILABLE],
])('keeps the regular message for %s', async (_, answer, message) => {
  fetch.mockImplementationOnce(answer)
  render(<LoginForm onLogin={vi.fn()} />)
  submit()
  expect((await screen.findByRole('alert')).textContent).toBe(message)
})
