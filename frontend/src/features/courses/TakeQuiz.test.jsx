import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import TakeQuiz from './TakeQuiz.jsx'

// AB#273. Only the network is replaced, so these tests also check quizTakingApi.js.
const PATH = '/course-1/quizzes/quiz-1'
const session = { access_token: 'my-token', user: { id: 'student-1', role: 'student' } }
const question = (id, text) => ({
  id, position: 1, question_text: text,
  options: [{ id: `${id}a`, position: 1, option_text: `${text} א` }, { id: `${id}b`, position: 2, option_text: `${text} ב` }],
})
const quiz = {
  id: 'quiz-1', course_id: 'course-1', title: 'בוחן 1', status: 'in_progress',
  opens_at: '2027-01-10T08:00:00Z', closes_at: '2027-01-10T09:00:00Z', started_at: '2027-01-10T08:05:00Z',
  submitted_at: null, answers: {}, questions: [question('q1', 'ראשונה'), question('q2', 'שנייה')],
}
const submittedQuiz = { ...quiz, status: 'submitted', submitted_at: '2027-01-10T08:30:00Z', answers: { q1: 'q1a' } }
const SAVED = [200, { saved_at: '2027-01-10T08:10:00Z', answered_count: 1 }]
let server // `METHOD action` -> [status, body] or an Error
let onBack

const sent = method => fetch.mock.calls
  .filter(([, options]) => options?.method === method)
  .map(([, options]) => JSON.parse(options.body).answers)
const option = name => screen.getByRole('radio', { name })
const click = name => fireEvent.click(screen.getByRole('button', { name }))
const tenSeconds = () => act(() => vi.advanceTimersByTimeAsync(10000))

async function open() {
  const view = render(<TakeQuiz session={session} courseId="course-1" quiz={{ id: 'quiz-1', title: 'בוחן 1' }} onBack={onBack} />)
  await screen.findByRole('radio', { name: 'ראשונה א' })
  return view
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  onBack = vi.fn()
  server = {
    'GET take': [200, quiz],
    'PUT answers': SAVED,
    'POST submit': [200, { submission_id: 's1', quiz_id: 'quiz-1', submitted_at: '2027-01-10T08:30:00Z', answered_count: 1, question_count: 2 }],
  }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const reply = server[`${options?.method ?? 'GET'} ${url.split(`/api/courses${PATH}/`)[1]}`]
    if (!reply) throw new Error(`unexpected request ${url}`)
    if (reply instanceof Error) throw reply
    return { ok: reply[0] < 400, status: reply[0], json: async () => reply[1] }
  }))
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('answering', () => {
  it('loads the questions and restores the saved draft', async () => {
    server['GET take'] = [200, { ...quiz, answers: { q1: 'q1b' } }]
    await open()

    expect(option('ראשונה ב')).toBeChecked()
    expect(option('שנייה א')).not.toBeChecked()
    expect(fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer my-token')
    expect(fetch.mock.calls[0][0]).not.toContain('student-1')
  })

  it('keeps one answer per question, and it can be changed', async () => {
    await open()
    fireEvent.click(option('ראשונה א'))
    fireEvent.click(option('ראשונה ב'))

    expect(option('ראשונה א')).not.toBeChecked()
    expect(option('ראשונה ב')).toBeChecked()
  })

  it('shows an error with a retry when the questions do not arrive', async () => {
    server['GET take'] = [503, {}]
    render(<TakeQuiz session={session} courseId="course-1" quiz={{ id: 'quiz-1', title: 'בוחן 1' }} onBack={onBack} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
    server['GET take'] = [200, quiz]
    click('ניסיון חוזר')
    expect(await screen.findByRole('radio', { name: 'ראשונה א' })).toBeInTheDocument()
  })

  it('explains that the quiz is not open', async () => {
    server['GET take'] = [409, { detail: 'Quiz is not open now' }]
    render(<TakeQuiz session={session} courseId="course-1" quiz={{ id: 'quiz-1', title: 'בוחן 1' }} onBack={onBack} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('הבוחן נסגר')
  })
})

describe('auto-save every 10 seconds', () => {
  it('sends only what changed, and nothing when there is no change', async () => {
    await open()
    await tenSeconds()
    expect(sent('PUT')).toEqual([])

    fireEvent.click(option('ראשונה א'))
    expect(screen.getByText(/עוד לא נשמרו/)).toBeInTheDocument()
    await tenSeconds()
    expect(sent('PUT')).toEqual([{ q1: 'q1a' }])
    expect(await screen.findByText('כל התשובות נשמרו.')).toBeInTheDocument()

    await tenSeconds()
    fireEvent.click(option('שנייה ב'))
    await tenSeconds()
    expect(sent('PUT')).toEqual([{ q1: 'q1a' }, { q2: 'q2b' }])
  })

  it('tries again after a network failure, without blocking the student', async () => {
    server['PUT answers'] = new TypeError('Failed to fetch')
    await open()
    fireEvent.click(option('ראשונה א'))
    await tenSeconds()
    expect(await screen.findByText(/השמירה לא הצליחה/)).toBeInTheDocument()
    fireEvent.click(option('שנייה א'))

    server['PUT answers'] = SAVED
    await tenSeconds()
    expect(sent('PUT').at(-1)).toEqual({ q1: 'q1a', q2: 'q2a' })
    expect(await screen.findByText('כל התשובות נשמרו.')).toBeInTheDocument()
  })

  it('does not lose an answer that changed while a save was running', async () => {
    await open()
    let finish
    fetch.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve({ ok: true, status: 200, json: async () => SAVED[1] })
    }))
    fireEvent.click(option('ראשונה א'))
    await tenSeconds()
    fireEvent.click(option('ראשונה ב'))
    await act(async () => finish())
    expect(screen.getByText(/עוד לא נשמרו/)).toBeInTheDocument()

    await tenSeconds()
    expect(sent('PUT')).toEqual([{ q1: 'q1a' }, { q1: 'q1b' }])
  })

  it('stops when the quiz closes', async () => {
    server['PUT answers'] = [409, { detail: 'Quiz is not open now' }]
    await open()
    fireEvent.click(option('ראשונה א'))
    await tenSeconds()
    expect(await screen.findByRole('alert')).toHaveTextContent('הבוחן לא הוגש')
    expect(option('ראשונה א')).toBeDisabled()
    await tenSeconds()
    expect(sent('PUT')).toHaveLength(1)
  })

  it('locks when the quiz was submitted in another tab', async () => {
    await open()
    server['PUT answers'] = [409, { detail: 'Quiz was already submitted' }]
    server['GET take'] = [200, submittedQuiz]
    fireEvent.click(option('ראשונה ב'))
    await tenSeconds()
    expect(await screen.findByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
    expect(option('ראשונה א')).toBeChecked()
  })

  it('saves the last answers when the student leaves the screen', async () => {
    const { unmount } = await open()
    fireEvent.click(option('ראשונה א'))
    unmount()
    expect(sent('PUT')).toEqual([{ q1: 'q1a' }])
    await tenSeconds()
    expect(sent('PUT')).toHaveLength(1)
  })
})

it('leaving during a save sends the newer answer after it', async () => {
  const { unmount } = await open()
  let finish
  fetch.mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({ ok: true, status: 200, json: async () => SAVED[1] })
  }))
  fireEvent.click(option('ראשונה א'))
  await tenSeconds()
  fireEvent.click(option('ראשונה ב'))
  unmount()
  await act(async () => finish())
  await waitFor(() => expect(sent('PUT')).toEqual([{ q1: 'q1a' }, { q1: 'q1b' }]))
})

describe('submitting', () => {
  it('asks first, and cancelling sends nothing', async () => {
    await open()
    fireEvent.click(option('ראשונה א'))
    click('הגשת הבוחן')

    const dialog = screen.getByRole('alertdialog', { name: 'להגיש את הבוחן?' })
    expect(dialog).toHaveTextContent('ענית על 1 מתוך 2 שאלות')
    expect(screen.getByRole('button', { name: 'ביטול' })).toHaveFocus()
    fireEvent.keyDown(dialog, { key: 'Escape' })

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(option('ראשונה א')).toBeEnabled()
    expect(sent('POST')).toEqual([])
  })

  it('sends the last answers, shows a receipt, locks the quiz and stops saving', async () => {
    await open()
    fireEvent.click(option('ראשונה א'))
    click('הגשת הבוחן')
    click('כן, להגיש')

    expect(await screen.findByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
    expect(screen.getByRole('status', { name: 'אישור הגשה' })).toHaveTextContent('נענו 1 מתוך 2')
    expect(sent('POST')).toEqual([{ q1: 'q1a' }])
    expect(option('ראשונה ב')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'הגשת הבוחן' })).not.toBeInTheDocument()
    await tenSeconds()
    expect(sent('PUT')).toEqual([])
  })

  it('stays locked after a refresh', async () => {
    server['GET take'] = [200, submittedQuiz]
    await open()
    expect(screen.getByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
    expect(option('ראשונה א')).toBeChecked()
    expect(option('ראשונה א')).toBeDisabled()
  })

  it('finds out that the quiz was submitted when the answer was lost', async () => {
    await open()
    click('הגשת הבוחן')
    server['POST submit'] = new TypeError('Failed to fetch')
    server['GET take'] = [200, submittedQuiz]
    click('כן, להגיש')
    expect(await screen.findByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says that the quiz was not submitted, and keeps the answers', async () => {
    server['POST submit'] = [502, {}]
    await open()
    fireEvent.click(option('ראשונה א'))
    click('הגשת הבוחן')
    click('כן, להגיש')
    expect(await screen.findByRole('alert')).toHaveTextContent('הבוחן לא הוגש.')
    expect(option('ראשונה א')).toBeChecked()

    server['POST submit'] = [200, { submitted_at: '2027-01-10T08:30:00Z' }]
    await waitFor(() => expect(screen.getByRole('button', { name: 'הגשת הבוחן' })).toBeEnabled())
    click('הגשת הבוחן')
    click('כן, להגיש')
    expect(await screen.findByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
  })

  it('says that the window closed before the quiz was submitted', async () => {
    server['POST submit'] = [409, { detail: 'Quiz is not open now' }]
    await open()
    click('הגשת הבוחן')
    click('כן, להגיש')
    expect(await screen.findByRole('alert')).toHaveTextContent('הבוחן נסגר')
  })
})
