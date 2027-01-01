// AB#323 (US 94): the menu follows the role in the database while the user is signed in.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from './App.jsx'
import { ROLE_CHECK_MS } from './features/core/myRole.js'

let roleAnswer
beforeEach(() => {
  AbortSignal.any ??= signals => signals[0] // missing in jsdom 25
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.stubGlobal('fetch', vi.fn(async url => {
    if (String(url).endsWith('/auth/login')) return Response.json({
      access_token: 't', token_type: 'bearer', expires_in: 900, user: { id: 'u1', username: 'u@example.test', role: 'student' },
    })
    return String(url).endsWith('/me/role') ? roleAnswer() : Response.json([])
  }))
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

async function signInAsStudent() {
  render(<App />)
  fireEvent.change(screen.getByLabelText('שם משתמש'), { target: { value: 'u@example.test' } })
  fireEvent.change(screen.getByLabelText('סיסמה'), { target: { value: 'pw' } })
  fireEvent.click(screen.getByRole('button', { name: 'התחבר' }))
  await screen.findByRole('heading', { name: 'לוח בקרה – סטודנט' })
}
const wait = ms => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
const button = name => screen.queryByRole('button', { name })

it('updates the menu and returns home when the role changed', async () => {
  roleAnswer = () => Response.json({ role: 'lecturer' })
  await signInAsStudent()
  fireEvent.click(button('לוח ציונים'))
  await wait(ROLE_CHECK_MS)
  expect(screen.getByRole('heading', { name: 'לוח בקרה – מרצה' })).toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent('התפקיד שלך במערכת השתנה')
  expect(button('לוח ציונים')).not.toBeInTheDocument()
  expect(button('צפייה בהגשות')).toBeInTheDocument()
})

it('a role change does not extend the session', async () => {
  roleAnswer = () => Response.json({ role: 'lecturer' })
  await signInAsStudent()
  await wait(890_000)
  expect(screen.getByRole('heading', { name: 'לוח בקרה – מרצה' })).toBeInTheDocument()
  await wait(11_000)
  expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
})

it.each([
  ['the same role', () => Response.json({ role: 'student' })],
  ['an unknown role', () => Response.json({ role: 'superuser' })],
  ['a service error', () => new Response(null, { status: 503 })],
  ['no connection', () => { throw new TypeError('network') }],
])('stays on the open screen after %s', async (_, answer) => {
  roleAnswer = answer
  await signInAsStudent()
  fireEvent.click(button('לוח ציונים'))
  await wait(ROLE_CHECK_MS)
  expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/me/role'))).toBe(true)
  expect(button('לוח ציונים')).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: /לוח בקרה/ })).not.toBeInTheDocument()
})

it.each([401, 403])('signs the user out when the role check answers %s', async status => {
  roleAnswer = () => Response.json({ detail: {} }, { status })
  await signInAsStudent()
  await wait(ROLE_CHECK_MS)
  expect(screen.getByRole('heading', { name: 'התחברות למערכת' })).toBeInTheDocument()
  expect(button('לוח ציונים')).not.toBeInTheDocument()
})
