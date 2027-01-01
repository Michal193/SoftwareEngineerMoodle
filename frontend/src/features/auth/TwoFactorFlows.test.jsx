import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import LoginForm from './LoginForm.jsx'
import TwoFactorSettings from '../profile/TwoFactorSettings.jsx'

const challenge = { status: 'PENDING_2FA', challenge_id: 'test-challenge', retry_after_seconds: 0 }
const session = {
  access_token: 'test-session', token_type: 'bearer', expires_in: 3600,
  user: { id: 'test-user', username: 'test@example.invalid', role: 'student' },
}
const json = (value, status = 200) => new Response(JSON.stringify(value), { status })

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  // jsdom does not implement AbortSignal.any. The network itself is mocked.
  vi.stubGlobal('AbortSignal', {
    any: signals => signals[0],
    timeout: () => new AbortController().signal,
  })
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

function submitLogin() {
  fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: 'test@example.invalid' } })
  fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'fixture-only' } })
  fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
}

async function enterCode(value = '123456') {
  fireEvent.change(await screen.findByLabelText('קוד אימות'), { target: { value } })
  fireEvent.click(screen.getByRole('button', { name: 'אימות הקוד' }))
}

describe('Login 2FA', () => {
  it('waits for OTP before passing a verified session to the app', async () => {
    fetch.mockResolvedValueOnce(json(challenge)).mockResolvedValueOnce(json(session))
    const onLogin = vi.fn()
    render(<LoginForm onLogin={onLogin} />)
    submitLogin()
    expect(await screen.findByLabelText('קוד אימות')).toHaveFocus()
    expect(onLogin).not.toHaveBeenCalled()
    await enterCode('12 34ab56')
    await waitFor(() => expect(onLogin).toHaveBeenCalledOnce())
    expect(onLogin).toHaveBeenCalledWith(session)
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ challenge_id: 'test-challenge', code: '123456' })
  })

  it('returns to login without exposing a session and preserves the inactive-account message', async () => {
    fetch.mockResolvedValueOnce(json(challenge))
      .mockResolvedValueOnce(json({ detail: { code: 'ACCOUNT_INACTIVE' } }, 403))
    const onLogin = vi.fn()
    render(<LoginForm onLogin={onLogin} />)
    submitLogin()
    await screen.findByLabelText('קוד אימות')
    fireEvent.click(screen.getByRole('button', { name: 'חזרה' }))
    expect(screen.queryByLabelText('קוד אימות')).not.toBeInTheDocument()
    submitLogin()
    expect(await screen.findByRole('alert')).toHaveTextContent('חשבונך הושבת')
    expect(onLogin).not.toHaveBeenCalled()
  })

  it.each([
    ['OTP_INVALID', 'קוד האימות שגוי'],
    ['OTP_EXPIRED', 'תוקף קוד האימות פג'],
    ['OTP_TOO_MANY_ATTEMPTS', 'למספר הניסיונות המרבי'],
  ])('shows %s without logging in', async (code, message) => {
    fetch.mockResolvedValueOnce(json(challenge)).mockResolvedValueOnce(json({ detail: { code } }, 400))
    const onLogin = vi.fn()
    render(<LoginForm onLogin={onLogin} />)
    submitLogin()
    await enterCode()
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(onLogin).not.toHaveBeenCalled()
  })

  it('replaces the challenge on resend and displays the new cooldown', async () => {
    fetch.mockResolvedValueOnce(json(challenge)).mockResolvedValueOnce(json({
      ...challenge, challenge_id: 'new-challenge', retry_after_seconds: 30,
    })).mockResolvedValueOnce(json(session))
    render(<LoginForm onLogin={vi.fn()} />)
    submitLogin()
    fireEvent.click(await screen.findByRole('button', { name: 'שליחת קוד מחדש' }))
    expect(await screen.findByRole('status')).toHaveTextContent('קוד חדש נשלח')
    expect(screen.getByRole('button', { name: /שליחה מחדש בעוד/ })).toBeDisabled()
    await enterCode()
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3))
    expect(JSON.parse(fetch.mock.calls[2][1].body).challenge_id).toBe('new-challenge')
  })

  it('keeps the login challenge open after a verification network error', async () => {
    fetch.mockResolvedValueOnce(json(challenge)).mockRejectedValueOnce(new Error('network'))
    const onLogin = vi.fn()
    render(<LoginForm onLogin={onLogin} />)
    submitLogin()
    await enterCode()
    expect(await screen.findByRole('alert')).toHaveTextContent('שירות האימות אינו זמין')
    expect(screen.getByRole('button', { name: 'אימות הקוד' })).toBeEnabled()
    expect(onLogin).not.toHaveBeenCalled()
  })
})

describe('Profile 2FA settings', () => {
  it('does not activate the switch until the server confirms verification', async () => {
    fetch.mockResolvedValueOnce(json(challenge)).mockResolvedValueOnce(json({ is_2fa_enabled: true }))
    const onChanged = vi.fn()
    render(<TwoFactorSettings enabled={false} token="synthetic" onChanged={onChanged} onSessionExpired={vi.fn()} />)
    fireEvent.click(screen.getByRole('switch'))
    await screen.findByLabelText('קוד אימות')
    expect(screen.getByRole('switch')).toHaveAttribute('aria-checked', 'false')
    expect(onChanged).not.toHaveBeenCalled()
    await enterCode()
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(true))
    expect(fetch.mock.calls[1][1].headers.Authorization).toBe('Bearer synthetic')
  })

  it('turns off 2FA only after server confirmation', async () => {
    let finish
    fetch.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const onChanged = vi.fn()
    render(<TwoFactorSettings enabled token="synthetic" onChanged={onChanged} onSessionExpired={vi.fn()} />)
    fireEvent.click(screen.getByRole('switch'))
    expect(screen.getByRole('switch')).toBeDisabled()
    expect(onChanged).not.toHaveBeenCalled()
    await act(async () => finish(json({ is_2fa_enabled: false })))
    expect(onChanged).toHaveBeenCalledWith(false)
    expect(fetch.mock.calls[0][1].method).toBe('DELETE')
  })

  it('retains the setting after a network failure', async () => {
    fetch.mockRejectedValueOnce(new Error('network'))
    const onChanged = vi.fn()
    render(<TwoFactorSettings enabled={false} token="synthetic" onChanged={onChanged} onSessionExpired={vi.fn()} />)
    fireEvent.click(screen.getByRole('switch'))
    expect(await screen.findByRole('alert')).toHaveTextContent('שירות האימות אינו זמין')
    expect(onChanged).not.toHaveBeenCalled()
  })

  it.each([
    ['OTP_INVALID', 400, 'קוד האימות שגוי'],
    ['OTP_EXPIRED', 410, 'תוקף קוד האימות פג'],
  ])('keeps the setting off after %s and allows cancellation', async (code, status, message) => {
    fetch.mockResolvedValueOnce(json(challenge))
      .mockResolvedValueOnce(json({ detail: { code } }, status))
    const onChanged = vi.fn()
    render(<TwoFactorSettings enabled={false} token="synthetic" onChanged={onChanged} onSessionExpired={vi.fn()} />)
    const setting = screen.getByRole('switch')
    expect(setting).toHaveAttribute('aria-checked', 'false')
    fireEvent.click(setting)
    await enterCode()
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(onChanged).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'חזרה' }))
    expect(screen.queryByLabelText('קוד אימות')).not.toBeInTheDocument()
    expect(setting).toBeEnabled()
    expect(setting).toHaveAttribute('aria-checked', 'false')
  })
})
