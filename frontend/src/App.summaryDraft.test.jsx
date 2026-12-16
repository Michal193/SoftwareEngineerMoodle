import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import App from './App.jsx'

vi.mock('./features/auth/LoginForm.jsx', () => ({
  default: ({ onLogin }) => (
    <>
      {['first', 'relogin', 'other', 'lecturer'].map(token => (
        <button key={token} onClick={() => onLogin({
          access_token: token,
          expires_in: 987,
          user: {
            id: token === 'other' ? 'student-b' : 'student-a',
            role: token === 'lecturer' ? 'lecturer' : 'student',
          },
        })}>{token}</button>
      ))}
    </>
  ),
}))

const originalText = 'הסיכום המקורי'
const saveLabel = 'שמירת סיכום'
const success = 'הסיכום נשמר בהצלחה.'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function click(name) {
  fireEvent.click(screen.getByRole('button', { name }))
}

function select(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

function openSummary() {
  click('סיכום חומר לימודי')
}

function logout() {
  click('עמוד הבית')
  click('סיום ההתחברות במסך זה')
}

function mockServer() {
  const state = { saves: [], allowed: true, delayedMaterials: null }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (url.endsWith('/student/courses')) return Response.json([{ id: '1', title: 'קורס אמיתי' }])
    if (url.endsWith('/student/courses/1/materials')) {
      if (state.delayedMaterials) return state.delayedMaterials
      return Response.json(state.allowed ? [{ id: '101', title: 'חומר אמיתי' }] : [])
    }
    if (/\/summary(?:\/course)?$/.test(url)) {
      return Response.json({ summary: state.nextText ?? originalText })
    }
    if (/\/summaries\/(demo|course)$/.test(url)) {
      return new Promise(resolve => state.saves.push({
        url, headers: options.headers, body: JSON.parse(options.body), resolve,
      }))
    }
    throw new Error('Unexpected endpoint')
  }))
  return state
}

async function chooseOriginal(source) {
  if (source === 'course') {
    select(/מקור חומר הלימוד/, 'course')
    await screen.findByRole('option', { name: 'קורס אמיתי' })
  }
  select(/בחירת קורס/, '1')
  if (source === 'course') await screen.findByRole('option', { name: 'חומר אמיתי' })
}

async function startSave(source = 'demo') {
  const state = mockServer()
  render(<App />)
  click('first')
  openSummary()
  await chooseOriginal(source)
  select(/בחירת חומר לימודי/, '101')
  select(/רמת פירוט/, 'short')
  click('יצירת סיכום')
  await screen.findByText(originalText)
  if (source === 'demo') {
    select(/בחירת קורס/, '2')
    select(/בחירת חומר לימודי/, '201')
  }
  select(/רמת פירוט/, 'detailed')
  click(saveLabel)
  expect(state.saves).toHaveLength(1)
  return state
}

async function expire(save) {
  await act(async () => save.resolve(new Response(null, { status: 401 })))
}

it('restores only in the original course and source and retries manually with the new session', async () => {
  const state = await startSave()
  const [original] = state.saves
  await expire(original)
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  click('relogin')
  openSummary()
  select(/בחירת קורס/, '2')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()

  await chooseOriginal('course')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  select(/מקור חומר הלימוד/, 'demo')
  await chooseOriginal('demo')
  expect(screen.getByText(originalText)).toBeVisible()
  expect(screen.getByRole('heading', { name: 'סיכום קצר' })).toBeVisible()
  expect(screen.queryByText(success)).not.toBeInTheDocument()
  expect(state.saves).toHaveLength(1)
  expect(original.body).toEqual({
    id: expect.any(String), course_id: '1', material_id: '101',
    summary: originalText, detail_level: 'short',
  })

  click(saveLabel)
  const retry = state.saves[1]
  expect(retry.url).toBe(original.url)
  expect(retry.body).toEqual(original.body)
  expect(retry.headers.Authorization).toBe('Bearer relogin')
  expect(screen.queryByText(success)).not.toBeInTheDocument()
  await act(async () => retry.resolve(Response.json({ id: retry.body.id }, { status: 201 })))
  expect(screen.getByText(success)).toBeVisible()
})

it.each([true, false])('waits for renewed course access before showing a draft (accessible: %s)', async allowed => {
  const state = await startSave('course')
  await expire(state.saves[0])
  let resolveMaterials
  state.delayedMaterials = new Promise(resolve => { resolveMaterials = resolve })
  click('relogin')
  openSummary()
  select(/מקור חומר הלימוד/, 'course')
  await screen.findByRole('option', { name: 'קורס אמיתי' })
  select(/בחירת קורס/, '1')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  await act(async () => resolveMaterials(Response.json(allowed ? [{ id: '101', title: 'חומר אמיתי' }] : [])))
  if (allowed) expect(await screen.findByText(originalText)).toBeVisible()
  else expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  expect(state.saves).toHaveLength(1)
  expect(screen.queryByText(success)).not.toBeInTheDocument()
})

async function restoreCourseDraft() {
  const state = await startSave('course')
  await expire(state.saves[0])
  click('relogin')
  openSummary()
  await chooseOriginal('course')
  expect(await screen.findByText(originalText)).toBeVisible()
  return state
}

async function revisitCourse() {
  select(/מקור חומר הלימוד/, 'demo')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  select(/מקור חומר הלימוד/, 'course')
  await screen.findByRole('option', { name: 'קורס אמיתי' })
  select(/בחירת קורס/, '1')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
}

it.each(['confirmed', 'removed', 'denied', 'network error'])(
  'hides a restored draft while rechecking the same course after a source change (%s)',
  async outcome => {
    const state = await restoreCourseDraft()
    let resolveMaterials, rejectMaterials
    state.delayedMaterials = new Promise((resolve, reject) => {
      resolveMaterials = resolve
      rejectMaterials = reject
    })
    await revisitCourse()
    expect(screen.getByText('טוען חומרי קורס…')).toBeVisible()
    await act(async () => {
      if (outcome === 'network error') rejectMaterials(new TypeError('Offline'))
      else if (outcome === 'denied') resolveMaterials(new Response(null, { status: 403 }))
      else resolveMaterials(Response.json(outcome === 'confirmed' ? [{ id: '101', title: 'חומר אמיתי' }] : []))
    })
    if (outcome === 'confirmed') expect(screen.getByText(originalText)).toBeVisible()
    else expect(screen.queryByText(originalText)).not.toBeInTheDocument()
    if (['denied', 'network error'].includes(outcome)) expect(screen.getByRole('alert')).toBeVisible()
    expect(state.saves).toHaveLength(1)
    expect(screen.queryByText(success)).not.toBeInTheDocument()
  }
)

it.each([true, false])('ignores a stale materials response after a newer response (current access: %s)', async allowed => {
  const state = await restoreCourseDraft()
  let finishOld, finishCurrent
  state.delayedMaterials = new Promise(resolve => { finishOld = resolve })
  await revisitCourse()
  state.delayedMaterials = new Promise(resolve => { finishCurrent = resolve })
  await revisitCourse()

  const rows = [{ id: '101', title: 'חומר אמיתי' }]
  await act(async () => finishCurrent(Response.json(allowed ? rows : [])))
  expect(Boolean(screen.queryByText(originalText))).toBe(allowed)
  await act(async () => finishOld(Response.json(allowed ? [] : rows)))
  expect(Boolean(screen.queryByText(originalText))).toBe(allowed)
  expect(state.saves).toHaveLength(1)
})

it.each(['other', 'lecturer', 'voluntary'])('discards the draft permanently after %s', async action => {
  const state = await startSave()
  await expire(state.saves[0])
  click(action === 'voluntary' ? 'relogin' : action)
  if (action === 'other') {
    openSummary()
    await chooseOriginal('demo')
    expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  }
  logout()
  click('relogin')
  openSummary()
  await chooseOriginal('demo')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
})

function captureExpiration() {
  const schedule = globalThis.setTimeout
  let expireTimer
  vi.spyOn(globalThis, 'setTimeout').mockImplementation((callback, delay, ...args) => {
    if (delay === 987000) expireTimer = callback
    return schedule(callback, delay, ...args)
  })
  return () => act(() => expireTimer())
}

it('accepts the save 401 just after the session timer fires', async () => {
  const expireTimer = captureExpiration()
  const state = await startSave()
  expireTimer()
  expect(screen.getByRole('button', { name: 'relogin' })).toBeVisible()
  await expire(state.saves[0])
  click('relogin')
  openSummary()
  await chooseOriginal('demo')
  expect(screen.getByText(originalText)).toBeVisible()
})

it.each(['signed out', 'same account', 'other account'])('ignores a stale save 401 after %s', async next => {
  const expireTimer = captureExpiration()
  const state = await startSave()
  if (next === 'signed out') logout()
  else {
    expireTimer()
    click(next === 'same account' ? 'relogin' : 'other')
  }
  await expire(state.saves[0])
  if (next === 'signed out') click('relogin')
  openSummary()
  await chooseOriginal('demo')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
})

it('discards a prior draft after successful generation of a different summary', async () => {
  const state = await startSave()
  await expire(state.saves[0])
  click('relogin')
  openSummary()
  select(/בחירת קורס/, '2')
  select(/בחירת חומר לימודי/, '201')
  select(/רמת פירוט/, 'detailed')
  state.nextText = 'סיכום חדש'
  click('יצירת סיכום')
  expect(await screen.findByText(state.nextText)).toBeVisible()
  click('עמוד הבית')
  openSummary()
  await chooseOriginal('demo')
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
})
