// #239 (US 94): the real login form -> the right dashboard, for all 4 roles.
// #257 (US 99): a protected screen cannot be reached by typing a URL in the browser.
// The whole <App/> is rendered; only the network is replaced.
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.jsx'
import { INVALID_CREDENTIALS, UNAVAILABLE } from './features/auth/login.js'
import { SCREEN_ROLES } from './features/core/ProtectedRoute.jsx'
import { ROLE_DASHBOARDS } from './features/core/RoleDashboard.jsx'

const ROLES = Object.keys(ROLE_DASHBOARDS)
let loginAnswer

beforeEach(() => {
  // jsdom 25 has no AbortSignal.any (every current browser has it); login.js uses it for its timeout.
  AbortSignal.any ??= signals => signals[0]
  vi.stubGlobal('fetch', vi.fn(async url =>
    String(url).endsWith('/api/core/auth/login') ? loginAnswer() : Response.json([])))
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

const sessionFor = role => ({
  access_token: `${role}-token`, token_type: 'bearer', expires_in: 900,
  user: { id: `${role}-id`, username: `${role}@example.test`, role },
})

async function signIn(role) {
  loginAnswer = () => Response.json(sessionFor(role))
  render(<App />)
  fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: `${role}@example.test` } })
  fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'pw' } })
  fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
  return screen.findByRole('heading', { name: ROLE_DASHBOARDS[role].title })
}

describe('login and routing for every role (#239)', () => {
  it('covers exactly the 4 roles of the system', () => {
    expect([...ROLES].sort()).toEqual(['admin', 'lecturer', 'student', 'teaching_assistant'])
  })

  it.each(ROLES)('%s lands on her own dashboard, and only on it', async role => {
    await signIn(role)
    for (const other of ROLES.filter(name => name !== role)) {
      expect(screen.queryByRole('heading', { name: ROLE_DASHBOARDS[other].title })).not.toBeInTheDocument()
    }
    const main = within(screen.getByRole('main'))
    const offered = main.getAllByRole('button', { name: /^מעבר אל/ }).map(button => button.textContent)
    expect(offered).toEqual(ROLE_DASHBOARDS[role].items.map(([, label]) => label))
  })

  it.each(ROLES)('no dashboard item of %s leads to a 403 page', role => {
    for (const [name] of ROLE_DASHBOARDS[role].items) {
      expect(SCREEN_ROLES[name] ?? ROLES).toContain(role)
    }
  })

  it.each(ROLES)('%s returns to the login form after signing out', async role => {
    await signIn(role)
    fireEvent.click(screen.getByRole('button', { name: 'סיום ההתחברות במסך זה' }))
    expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: ROLE_DASHBOARDS[role].title })).not.toBeInTheDocument()
  })

  it.each([
    ['wrong password', INVALID_CREDENTIALS, () => new Response(null, { status: 401 })],
    ['unknown role', UNAVAILABLE, () => Response.json(sessionFor('superuser'))],
    ['no role assigned', 'טרם הוגדר תפקיד לחשבון. יש לפנות למנהל המערכת.',
      () => Response.json({ detail: { code: 'ROLE_NOT_ASSIGNED' } }, { status: 403 })],
  ])('stays on the login form: %s', async (_, message, answer) => {
    loginAnswer = answer
    render(<App />)
    fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: 'x@example.test' } })
    fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'pw' } })
    fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
  })
})

describe('typing a protected address in the browser (#257)', () => {
  const addresses = [...Object.keys(SCREEN_ROLES), 'user-import', 'user-blocking', 'profile', 'admin']
    .flatMap(name => [`/${name}`, `/#${name}`, `/?screen=${name}`])

  it.each(addresses)('%s without a login shows only the login form', address => {
    window.history.replaceState(null, '', address)
    render(<App />)
    expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled() // nothing was requested from any service
  })

  it.each(['/user-blocking', '/#user-import', '/?screen=user-blocking&role=admin'])(
    '%s does not give a student an admin screen', async address => {
      window.history.replaceState(null, '', address)
      await signIn('student')
      expect(screen.queryByRole('button', { name: 'חסימת משתמשים' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'ייבוא משתמשים' })).not.toBeInTheDocument()
    })
})

describe('the session ends when the token expires (#261)', () => {
  afterEach(() => vi.useRealTimers())

  it('leaves a protected screen when the 15 minutes are over', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    await signIn('student')
    fireEvent.click(screen.getByRole('button', { name: 'לוח ציונים' }))
    await act(async () => { vi.advanceTimersByTime(890 * 1000) })
    expect(screen.queryByRole('heading', { name: 'התחברות למערכת' })).not.toBeInTheDocument()
    await act(async () => { vi.advanceTimersByTime(11 * 1000) })
    expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('ההתחברות הסתיימה')
    expect(screen.queryByRole('button', { name: 'לוח ציונים' })).not.toBeInTheDocument()
  })

  it('leaves the security log when the server answers 401', async () => {
    fetch.mockImplementation(async url => String(url).endsWith('/auth/login') ? loginAnswer()
      : String(url).includes('/security-log') ? new Response(null, { status: 401 }) : Response.json([]))
    await signIn('admin')
    fireEvent.click(screen.getByRole('button', { name: 'מעבר אל יומן אבטחה' }))
    expect(await screen.findByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'יומן אבטחה' })).not.toBeInTheDocument()
  })
})
