import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import QuizzesSection from './QuizzesSection.jsx'
import { parseWindow, quizStatus, toLocalInput } from './quizWindow.js'

// Only the network is replaced, so these tests also check quizzesApi.js.
const lecturer = { access_token: 'my-token', user: { role: 'lecturer' } }
const student = { access_token: 'my-token', user: { role: 'student' } }
const HOUR = 3600000
const at = hours => new Date(Date.now() + hours * HOUR).toISOString()
const draft = {
  id: 'quiz-1', course_id: 'course-1', title: 'בוחן 1',
  is_published: false, opens_at: null, closes_at: null, published_at: null,
}
const published = (opens, closes, extra) => ({
  ...draft, is_published: true, opens_at: at(opens), closes_at: at(closes), published_at: at(-5), ...extra,
})
let server // `METHOD path` -> [status, body]

const patches = () => fetch.mock.calls.filter(([, options]) => options?.method === 'PATCH')

beforeEach(() => {
  server = {
    'GET /mine': [200, [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'lecturer' }]],
    'GET /course-1/quizzes': [200, [draft]],
    'PATCH /course-1/quizzes/quiz-1/publish': [200, published(-1, 1)],
  }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const reply = server[`${options?.method ?? 'GET'} ${url.split('/api/courses')[1]}`]
    if (!reply) throw new Error(`unexpected request ${url}`)
    return { ok: reply[0] < 400, status: reply[0], json: async () => reply[1] }
  }))
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('the window', () => {
  it('needs both times, in the right order, and sends them in UTC', () => {
    expect(parseWindow('', '2027-01-10T09:00').error).toBeTruthy()
    expect(parseWindow('2027-01-10T09:00', '').error).toBeTruthy()
    expect(parseWindow('2027-01-10T09:00', '2027-01-10T09:00').error).toBeTruthy()
    expect(parseWindow('2027-01-10T09:00', '2027-01-10T08:00').error).toBeTruthy()
    expect(parseWindow('2027-01-10T08:00', '2027-01-10T09:00')).toEqual({
      opensAt: new Date(2027, 0, 10, 8).toISOString(), closesAt: new Date(2027, 0, 10, 9).toISOString(),
    })
    expect(toLocalInput(new Date(2027, 0, 10, 8).toISOString())).toBe('2027-01-10T08:00')
  })

  it('is open from the opening moment until just before the closing moment', () => {
    const quiz = { is_published: true, opens_at: '2027-01-10T08:00:00Z', closes_at: '2027-01-10T09:00:00Z' }
    const status = time => quizStatus(quiz, Date.parse(`2027-01-10T${time}Z`))
    expect([status('07:59:59'), status('08:00:00'), status('08:59:59'), status('09:00:00')])
      .toEqual(['upcoming', 'open', 'open', 'closed'])
    expect(quizStatus(draft)).toBe('draft')
  })
})

describe('publishing a quiz', () => {
  const choose = (opens, closes) => {
    fireEvent.change(screen.getByLabelText('פתיחה:'), { target: { value: opens } })
    fireEvent.change(screen.getByLabelText('סגירה:'), { target: { value: closes } })
    fireEvent.click(screen.getByRole('button', { name: 'פרסום הבוחן' }))
  }

  it('publishes a draft and shows its new status', async () => {
    render(<QuizzesSection session={lecturer} />)
    expect(await screen.findByText('מצב: טיוטה')).toBeInTheDocument()
    choose('2027-01-10T08:00', '2027-01-10T09:00')

    expect(await screen.findByText(/מצב: פתוח/)).toBeInTheDocument()
    expect(screen.getByText('הבוחן פורסם.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'עדכון המועדים' })).toBeInTheDocument()
    expect(JSON.parse(patches()[0][1].body)).toEqual({
      opens_at: new Date(2027, 0, 10, 8).toISOString(), closes_at: new Date(2027, 0, 10, 9).toISOString(),
    })
    expect(patches()[0][1].headers.Authorization).toBe('Bearer my-token')
  })

  it.each([
    ['', '2027-01-10T09:00', 'יש לבחור תאריך ושעה לפתיחה ולסגירה.'],
    ['2027-01-10T09:00', '2027-01-10T09:00', 'מועד הסגירה חייב להיות אחרי מועד הפתיחה.'],
  ])('sends nothing when the times are wrong (%s, %s)', async (opens, closes, message) => {
    render(<QuizzesSection session={lecturer} />)
    await screen.findByText('מצב: טיוטה')
    choose(opens, closes)
    expect(screen.getByRole('alert')).toHaveTextContent(message)
    expect(patches()).toHaveLength(0)
  })

  it('explains that a quiz without valid questions was not published', async () => {
    server['PATCH /course-1/quizzes/quiz-1/publish'] = [422, { detail: 'לא ניתן לפרסם בוחן ללא שאלות תקינות.' }]
    render(<QuizzesSection session={lecturer} />)
    await screen.findByText('מצב: טיוטה')
    choose('2027-01-10T08:00', '2027-01-10T09:00')
    expect(await screen.findByText('לא ניתן לפרסם בוחן ללא שאלות תקינות.')).toBeInTheDocument()
    expect(screen.getByText('מצב: טיוטה')).toBeInTheDocument()
  })

  it('lists the status of every quiz', async () => {
    server['GET /course-1/quizzes'] = [200, [
      draft, published(1, 2, { id: 'q2' }), published(-1, 1, { id: 'q3' }), published(-2, -1, { id: 'q4' }),
    ]]
    render(<QuizzesSection session={lecturer} />)
    const statuses = await screen.findAllByText(/^מצב:/)
    expect(statuses.map(item => item.textContent.split('.')[0])).toEqual([
      'מצב: טיוטה', 'מצב: טרם נפתח', 'מצב: פתוח', 'מצב: סגור',
    ])
  })
})

describe('the student list', () => {
  const listUrl = 'GET /course-1/quizzes/published'
  const row = (status, extra) => ({
    id: 'quiz-1', course_id: 'course-1', title: 'בוחן 1', opens_at: at(-1), closes_at: at(1), status, ...extra,
  })
  const startButton = () => screen.getByRole('button', { name: 'התחלת בוחן 1' })

  beforeEach(() => {
    server['GET /mine'] = [200, [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'student' }]]
    server[listUrl] = [200, [row('open')]]
  })

  it('starts a quiz only while it is open', async () => {
    server[listUrl] = [200, [
      row('upcoming', { id: 'a', title: 'א' }), row('closed', { id: 'b', title: 'ב' }), row('open'),
    ]]
    render(<QuizzesSection session={student} />)
    expect(await screen.findByRole('button', { name: 'התחלת א' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'התחלת ב' })).toBeDisabled()
    expect(screen.queryByLabelText('כותרת הבוחן')).not.toBeInTheDocument()

    fireEvent.click(startButton())
    fireEvent.click(await screen.findByRole('button', { name: 'חזרה לרשימת הבחנים' }))
    expect(await screen.findByRole('button', { name: 'התחלת בוחן 1' })).toBeEnabled()
  })

  it('refuses to start when the window closed while the list was open', async () => {
    render(<QuizzesSection session={student} />)
    await screen.findByText('בוחן 1')
    server[listUrl] = [200, [row('closed')]]
    fireEvent.click(startButton())

    expect(await screen.findByRole('alert')).toHaveTextContent('הבוחן כבר לא פתוח')
    expect(startButton()).toBeDisabled()
  })

  it('does not start when the server cannot confirm that the quiz is open', async () => {
    render(<QuizzesSection session={student} />)
    await screen.findByText('בוחן 1')
    server[listUrl] = [503, {}]
    fireEvent.click(startButton())
    expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לבדוק אם הבוחן פתוח')
    expect(startButton()).toBeEnabled()
  })

  it('opens by itself when the time arrives', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    server[listUrl] = [200, [row('upcoming')]]
    render(<QuizzesSection session={student} />)
    await screen.findByText('בוחן 1')
    expect(startButton()).toBeDisabled()

    server[listUrl] = [200, [row('open')]]
    await act(() => vi.advanceTimersByTimeAsync(30000))
    await waitFor(() => expect(startButton()).toBeEnabled())
  })

  describe('after submitting', () => {
    const gradeUrl = 'GET /course-1/quizzes/quiz-1/grade'
    const viewButton = () => screen.findByRole('button', { name: 'צפייה בהגשה של בוחן 1' })
    const quiz = {
      questions: [{ id: 'q-1', question_text: 'שאלה', options: [{ id: 'o-1', option_text: 'תשובה' }] }],
      answers: { 'q-1': 'o-1' }, opens_at: at(-1), closes_at: at(1),
    }
    const submittedQuiz = { ...quiz, status: 'submitted', submitted_at: at(0) }

    it.each(['open', 'closed'])('offers to view the submission while the quiz is %s', async status => {
      server[listUrl] = [200, [row(status)]]
      server[gradeUrl] = [200, { results_published: false }]
      server['GET /course-1/quizzes/quiz-1/take'] = [200, submittedQuiz]
      render(<QuizzesSection session={student} />)

      const button = await viewButton()
      expect(screen.queryByRole('button', { name: 'התחלת בוחן 1' })).not.toBeInTheDocument()
      fireEvent.click(button)
      expect(await screen.findByText('הבוחן הוגש בהצלחה')).toBeInTheDocument()
      expect(screen.getByLabelText('תשובה')).toBeDisabled()
    })

    it('changes the button when the student comes back from submitting', async () => {
      server[gradeUrl] = [404, { detail: 'No submitted quiz' }]
      server['GET /course-1/quizzes/quiz-1/take'] = [200, { ...quiz, status: 'draft', submitted_at: null }]
      server['POST /course-1/quizzes/quiz-1/submit'] = [200, { submitted_at: at(0) }]
      render(<QuizzesSection session={student} />)
      await screen.findByText('בוחן 1')
      fireEvent.click(startButton())
      fireEvent.click(await screen.findByRole('button', { name: 'הגשת הבוחן' }))
      fireEvent.click(screen.getByRole('button', { name: 'כן, להגיש' }))
      await screen.findByText('הבוחן הוגש בהצלחה')

      server[gradeUrl] = [200, { results_published: false }]
      fireEvent.click(screen.getByRole('button', { name: 'חזרה לרשימת הבחנים' }))
      expect(await viewButton()).toBeEnabled()
    })

    it('keeps the start button when the check fails, and checks again on the next refresh', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      server[gradeUrl] = [503, {}]
      render(<QuizzesSection session={student} />)
      await screen.findByText('בוחן 1')
      expect(startButton()).toBeEnabled()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()

      server[gradeUrl] = [200, { results_published: true, score: 1, max_score: 1 }]
      await act(() => vi.advanceTimersByTimeAsync(30000))
      expect(await viewButton()).toBeEnabled()
    })

    it('asks only once about a quiz that was not submitted', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      server[gradeUrl] = [404, { detail: 'No submitted quiz' }]
      render(<QuizzesSection session={student} />)
      await screen.findByText('בוחן 1')
      await act(() => vi.advanceTimersByTimeAsync(60000))
      expect(startButton()).toBeEnabled()
      expect(fetch.mock.calls.filter(([url]) => url.endsWith('/grade'))).toHaveLength(1)
    })
  })

  it('shows an empty list, and an error with a retry', async () => {
    server[listUrl] = [502, {}]
    render(<QuizzesSection session={student} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
    server[listUrl] = [200, []]
    fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
    expect(await screen.findByText('עדיין לא פורסמו בחנים בקורס זה.')).toBeInTheDocument()
  })
})
