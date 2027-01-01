import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import QuizzesSection from './QuizzesSection.jsx'

// AB#275, through the quizzes screen. Only the network is replaced.
const student = { access_token: 'my-token', user: { id: 'student-1', role: 'student' } }
const lecturer = { access_token: 'staff-token', user: { id: 'lecturer-1', role: 'lecturer' } }
const window_ = { opens_at: '2026-01-10T08:00:00Z', closes_at: '2026-01-10T09:00:00Z' }
const row = { id: 'quiz-1', course_id: 'course-1', title: 'בוחן 1', status: 'closed', ...window_ }
const grade = { results_published: true, score: 2.5, max_score: 7.5, submitted_at: '2026-01-10T08:30:00Z' }
const QUIZ = '/course-1/quizzes/quiz-1'
let server // `METHOD path` -> [status, body] or an Error

beforeEach(() => {
  server = {
    'GET /mine': [200, [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'student' }]],
    'GET /course-1/quizzes/published': [200, [row]],
    [`GET ${QUIZ}/grade`]: [200, grade],
  }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const reply = server[`${options?.method ?? 'GET'} ${url.split('/api/courses')[1]}`]
    if (!reply) throw new Error(`unexpected request ${url}`)
    if (reply instanceof Error) throw reply
    return { ok: reply[0] < 400, status: reply[0], json: async () => reply[1] }
  }))
})
afterEach(() => vi.unstubAllGlobals())

const openGrade = async () => {
  const view = render(<QuizzesSection session={student} />)
  fireEvent.click(await screen.findByRole('button', { name: 'הציון שלי בבוחן 1' }))
  return view
}

describe("the student's grade", () => {
  it('shows the exact score after publishing, and sends no student ID', async () => {
    await openGrade()
    expect(await screen.findByText('ציון: 2.5 מתוך 7.5 נקודות')).toBeInTheDocument()
    expect(screen.getByText(/מועד ההגשה/)).toBeInTheDocument()

    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toMatch(/\/quizzes\/quiz-1\/grade$/)
    expect(options.headers).toEqual({ Authorization: 'Bearer my-token' })
    expect(fetch.mock.calls.some(call => JSON.stringify(call).includes('student-1'))).toBe(false)
  })

  it('shows a zero as a grade', async () => {
    server[`GET ${QUIZ}/grade`] = [200, { ...grade, score: 0 }]
    await openGrade()
    expect(await screen.findByText('ציון: 0 מתוך 7.5 נקודות')).toBeInTheDocument()
  })

  it('shows only a message before the results are published', async () => {
    server[`GET ${QUIZ}/grade`] = [200, { results_published: false, score: 2.5 }]
    await openGrade()
    expect(await screen.findByText('התוצאות טרם פורסמו.')).toBeInTheDocument()
    expect(screen.queryByText(/2\.5/)).not.toBeInTheDocument()
  })

  it.each([
    [404, { detail: 'No submitted quiz' }, 'לא הגשת את הבוחן הזה'],
    [401, {}, 'התחברו מחדש'],
    [403, {}, 'אין לך הרשאה'],
    [503, {}, 'השירות אינו זמין כרגע'],
    [200, { results_published: true }, 'השירות אינו זמין כרגע'], // an answer without a score
  ])('explains status %i', async (status, body, text) => {
    server[`GET ${QUIZ}/grade`] = [status, body]
    await openGrade()
    expect(await screen.findByRole('alert')).toHaveTextContent(text)
    expect(screen.queryByText(/מתוך/)).not.toBeInTheDocument()
  })

  it('forgets the grade when the screen closes or the user changes', async () => {
    const { rerender } = await openGrade()
    await screen.findByText(/2\.5/)
    let answer
    fetch.mockImplementation(() => new Promise(resolve => { answer = resolve }))
    rerender(<QuizzesSection session={{ ...student, access_token: 'other-token' }} />)
    expect(screen.queryByText(/2\.5/)).not.toBeInTheDocument()
    expect(answer).toBeDefined()

    fireEvent.click(screen.getByRole('button', { name: 'חזרה לרשימת הבחנים' }))
    expect(screen.queryByText(/מתוך/)).not.toBeInTheDocument()
  })
})

describe('publishing the results', () => {
  const quiz = { ...row, is_published: true, results_published: false }

  beforeEach(() => {
    server['GET /mine'] = [200, [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'lecturer' }]]
    server['GET /course-1/quizzes'] = [200, [quiz]]
  })
  const publish = async () =>
    fireEvent.click(await screen.findByRole('button', { name: 'פרסום התוצאות של בוחן 1' }))

  it('publishes them once', async () => {
    server[`PATCH ${QUIZ}/results/publish`] = [200, {
      id: 'quiz-1', results_published: true, results_published_at: '2026-01-10T10:00:00Z',
    }]
    render(<QuizzesSection session={lecturer} />)
    await publish()
    expect(await screen.findByText('התוצאות פורסמו לסטודנטים.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /פרסום התוצאות/ })).not.toBeInTheDocument()
  })

  it('explains that the quiz is still open', async () => {
    server[`PATCH ${QUIZ}/results/publish`] = [409, { detail: 'Quiz has not closed yet' }]
    render(<QuizzesSection session={lecturer} />)
    await publish()
    expect(await screen.findByRole('alert')).toHaveTextContent('רק אחרי שהבוחן נסגר')
  })

  it('is not offered for a draft', async () => {
    server['GET /course-1/quizzes'] = [200, [{ ...quiz, is_published: false }]]
    render(<QuizzesSection session={lecturer} />)
    await screen.findByRole('heading', { name: 'בוחן 1' })
    expect(screen.queryByRole('button', { name: /פרסום התוצאות/ })).not.toBeInTheDocument()
  })
})
