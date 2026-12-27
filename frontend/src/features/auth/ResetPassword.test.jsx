import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import ResetPassword from './ResetPassword.jsx'
import { readAuthRedirect } from './passwordReset.js'

afterEach(() => vi.unstubAllGlobals())

it('reads the recovery, invite and error fragments from the Supabase link', () => {
  expect(readAuthRedirect('#access_token=abc&type=recovery')).toEqual({ kind: 'recovery', token: 'abc' })
  expect(readAuthRedirect('#access_token=abc&type=invite')).toEqual({ kind: 'invite', token: 'abc' })
  expect(readAuthRedirect('#error=access_denied&error_code=otp_expired').kind).toBe('error')
  expect(readAuthRedirect('#access_token=abc&type=magiclink')).toEqual({ kind: 'invite', token: 'abc' })
  expect(readAuthRedirect('#access_token=abc&type=email_change')).toBeNull()
  expect(readAuthRedirect('')).toBeNull()
})

it('shows a clear message and a new-link button for an expired or used link', () => {
  const onRequestNew = vi.fn()
  render(<ResetPassword redirect={{ kind: 'error', code: 'otp_expired' }} onRequestNew={onRequestNew} />)
  expect(screen.getByRole('alert').textContent).toContain('כבר נוצל')
  fireEvent.click(screen.getByText('בקשת קישור חדש'))
  expect(onRequestNew).toHaveBeenCalled()
})

it('checks the password policy before calling the server', () => {
  const fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  render(<ResetPassword redirect={{ kind: 'recovery', token: 't' }} />)
  fireEvent.change(screen.getByLabelText('סיסמה חדשה'), { target: { value: 'short' } })
  fireEvent.change(screen.getByLabelText('אימות סיסמה'), { target: { value: 'short' } })
  fireEvent.click(screen.getByText('שמירת הסיסמה'))
  expect(screen.getByRole('alert').textContent).toContain('8 תווים')
  expect(fetchMock).not.toHaveBeenCalled()
})

it('sends the link token as bearer and shows success', async () => {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ message: 'הסיסמה עודכנה.' }), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  render(<ResetPassword redirect={{ kind: 'recovery', token: 'link-token' }} />)
  fireEvent.change(screen.getByLabelText('סיסמה חדשה'), { target: { value: 'newpass123' } })
  fireEvent.change(screen.getByLabelText('אימות סיסמה'), { target: { value: 'newpass123' } })
  fireEvent.click(screen.getByText('שמירת הסיסמה'))
  expect(await screen.findByRole('status')).toHaveTextContent('הסיסמה עודכנה.')
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toContain('/api/core/auth/password-reset/complete')
  expect(options.headers.Authorization).toBe('Bearer link-token')
})
