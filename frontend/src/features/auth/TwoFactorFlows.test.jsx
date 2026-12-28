import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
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

async function enterCode(value = '123456') {
  fireEvent.change(await screen.findByLabelText('קוד אימות'), { target: { value } })
  fireEvent.click(screen.getByRole('button', { name: 'אימות הקוד' }))
}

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
})
