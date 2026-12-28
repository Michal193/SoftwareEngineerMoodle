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
  click('יציאה')
}

function mockServer(overrides = {}) {
  const state = { saves: [], allowed: true, delayedMaterials: null, ...overrides }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (url.includes('/api/analytics/notifications?')) {
      return state.poll?.(options.headers.Authorization, options.signal) ?? Response.json([])
    }
    if (/\/api\/analytics\/notifications\/[^/]+\/read$/.test(url)) {
      return state.markRead?.(options) ?? Response.json({})
    }
    if (/\/api\/courses\/course-1\/(topics|materials)$/.test(url) ||
        url.includes('/api/analytics/tasks?')) return Response.json([])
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

async function startSave(source = 'demo', overrides) {
  const state = mockServer(overrides)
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

it.each(['relogin', 'other'])('handles a polling 401 during a pending save before login as %s', async next => {
  let finishPoll
  const state = await startSave('demo', {
    poll: token => token === 'Bearer first' ? new Promise(resolve => { finishPoll = resolve }) : Response.json([]),
  })
  await act(async () => finishPoll(new Response(null, { status: 401 })))
  expect(screen.getByRole('button', { name: 'relogin' })).toBeVisible()
  expect(screen.queryByText(originalText)).not.toBeInTheDocument()
  await expire(state.saves[0])
  click(next)
  openSummary()
  await chooseOriginal('demo')
  expect(Boolean(screen.queryByText(originalText))).toBe(next === 'relogin')
  expect(state.saves).toHaveLength(1)
  expect(screen.queryByText(success)).not.toBeInTheDocument()
})

const privateToast = {
  id: 42, title: 'התראה פרטית', message: 'תוכן פרטי',
  notification_type: 'grades', link_url: '/courses/1/grades',
}

it.each([200, 401])('ignores a polling response from a signed-out account (HTTP %s)', async status => {
  let finishPoll, oldSignal
  mockServer({
    poll: (token, signal) => token === 'Bearer first'
      ? new Promise(resolve => { finishPoll = resolve; oldSignal = signal })
      : Response.json([]),
  })
  render(<App />)
  click('first')
  logout()
  expect(oldSignal.aborted).toBe(true)
  click('other')
  await act(async () => finishPoll(status === 200 ? Response.json([privateToast]) : new Response(null, { status })))
  expect(screen.getByText('התחברת בהצלחה.')).toBeVisible()
  expect(screen.queryByText(privateToast.title)).not.toBeInTheDocument()
})

it('clears private notifications and ignores late toast navigation after a new login', async () => {
  let finishRead
  const otherToast = { ...privateToast, title: 'התראה לחשבון השני', message: 'תוכן לחשבון השני' }
  const remainingToast = { ...privateToast, id: 43, title: 'התראה פרטית נוספת' }
  mockServer({
    poll: token => Response.json(token === 'Bearer first' ? [privateToast, remainingToast] : [otherToast]),
    markRead: () => new Promise(resolve => { finishRead = resolve }),
  })
  render(<App />)
  click('first')
  fireEvent.click(await screen.findByText(privateToast.title))
  expect(finishRead).toBeTypeOf('function')
  expect(screen.getByText(remainingToast.title)).toBeVisible()
  logout()
  click('other')
  expect(await screen.findByText(otherToast.title)).toBeVisible()
  await act(async () => finishRead(Response.json({ id: privateToast.id })))
  expect(screen.getByText('התחברת בהצלחה.')).toBeVisible()
  expect(screen.queryByText(privateToast.title)).not.toBeInTheDocument()
  expect(screen.queryByText(remainingToast.title)).not.toBeInTheDocument()
  expect(screen.queryByText(privateToast.message)).not.toBeInTheDocument()
  expect(screen.getByText(otherToast.title)).toBeVisible()
})

it('keeps Courses, Analytics and notification settings reachable in the same session', async () => {
  mockServer()
  render(<App />)
  click('first')
  click('נושאים וחומרי לימוד')
  expect(await screen.findByRole('heading', { name: 'נושאים וחומרי לימוד' })).toBeVisible()
  click('רשימת המשימות שלי')
  expect(await screen.findByRole('heading', { name: 'משימות פתוחות' })).toBeVisible()
  click('לוח ציונים')
  expect(screen.getByRole('heading', { name: 'לוח ציונים' })).toBeVisible()
  click('הגדרות התראות')
  expect(await screen.findByRole('heading', { name: 'הגדרות התראות אישיות' })).toBeVisible()
})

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

it('highlights course navigation and resumes the enrolled course from the dashboard', async () => {
  mockServer()
  render(<App />)
  click('first')
  fireEvent.click(await screen.findByRole('button', { name: 'קורס אמיתי' }))
  expect(await screen.findByText('חומר אמיתי')).toBeVisible()
  expect(screen.getByRole('button', { name: 'הקורסים שלי' })).toHaveAttribute('aria-current', 'page')
  click('עמוד הבית')
  fireEvent.click(await screen.findByRole('button', { name: 'חזרה לקורס' }))
  expect(await screen.findByText('חומר אמיתי')).toBeVisible()
})

for (const login of ['first', 'lecturer']) {
  it(`keeps navigation and sign-out unique on the ${login} home screen`, async () => {
    mockServer()
    render(<App />)
    click(login)
    if (login === 'first') await screen.findByRole('button', { name: 'קורס אמיתי' })
    const nav = screen.getByRole('navigation', { name: 'ניווט ראשי' })
    for (const button of nav.querySelectorAll('button')) {
      expect(screen.getAllByRole('button', { name: button.textContent.trim(), exact: true })).toHaveLength(1)
    }
    expect(screen.getAllByRole('button', { name: 'יציאה', exact: true })).toHaveLength(1)
    expect(screen.queryByRole('button', { name: /מעבר אל|סיום ההתחברות|הדמיית התראת ציון|לכל הקורסים/ })).not.toBeInTheDocument()
  })
}
