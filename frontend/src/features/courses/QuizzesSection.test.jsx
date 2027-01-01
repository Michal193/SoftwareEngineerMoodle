import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import QuizzesSection from './QuizzesSection.jsx'

// Only the network is replaced, so these tests also check quizzesApi.js and quizDraft.js.
const lecturer = { access_token: 'my-token', user: { role: 'lecturer' } }
const student = { access_token: 'my-token', user: { role: 'student' } }
const saved = {
  id: 'quiz-1', course_id: 'course-1', title: 'בוחן 1', created_at: '2026-12-30T08:00:00Z',
  is_published: false, opens_at: null, closes_at: null, published_at: null,
}
const questions = [{
  id: 'q1', position: 1, question_text: 'כמה זה 1+1?',
  options: [
    { id: 'o1', position: 1, option_text: '2', is_correct: true },
    { id: 'o2', position: 2, option_text: '3', is_correct: false },
  ],
}]
let server // `METHOD path` -> [status, body] or an Error

const calls = method => fetch.mock.calls.filter(([, options]) => (options?.method ?? 'GET') === method)

beforeEach(() => {
  server = {
    'GET /mine': [200, [{ id: 'course-1', title: 'הנדסת תוכנה', role: 'lecturer' }, { id: 'course-2', title: 'רשתות', role: 'student' }]],
    'GET /course-1/quizzes': [200, []],
    'POST /course-1/quizzes': [201, saved],
    'GET /course-1/quizzes/quiz-1': [200, { ...saved, questions }],
    'GET /course-1/quizzes/published': [200, []],
    'GET /course-2/quizzes/published': [200, []],
  }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const reply = server[`${options?.method ?? 'GET'} ${url.split('/api/courses')[1]}`]
    if (!reply) throw new Error(`unexpected request ${url}`)
    if (reply instanceof Error) throw reply
    return { ok: reply[0] < 400, status: reply[0], json: async () => reply[1] }
  }))
})
afterEach(() => vi.unstubAllGlobals())

const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
const click = name => fireEvent.click(screen.getByRole('button', { name }))

async function openForm() {
  render(<QuizzesSection session={lecturer} />)
  await screen.findByText('עדיין אין בחנים בקורס זה.')
}

function fillQuiz() {
  type('כותרת הבוחן', ' בוחן 1 ')
  type('נוסח השאלה', 'כמה זה 1+1?')
  type('אפשרות 1 לשאלה 1', '2')
  type('אפשרות 2 לשאלה 1', '3')
  fireEvent.click(screen.getByLabelText('אפשרות 1 היא התשובה הנכונה לשאלה 1'))
}

describe('creating a quiz', () => {
  it('saves the quiz, clears the form and shows the quiz in the list', async () => {
    await openForm()
    fillQuiz()
    click('הוספת אפשרות') // left empty, so it is not part of the quiz
    server['GET /course-1/quizzes'] = [200, [saved]]
    click('שמירת הבוחן')

    expect(await screen.findByText('הבוחן "בוחן 1" נשמר.')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'בוחן 1' })).toBeInTheDocument()
    expect(screen.getByLabelText('כותרת הבוחן')).toHaveValue('')
    const [[, request]] = calls('POST')
    expect(request.headers.Authorization).toBe('Bearer my-token')
    expect(JSON.parse(request.body)).toEqual({
      title: 'בוחן 1',
      questions: [{
        question_text: 'כמה זה 1+1?',
        options: [{ option_text: '2', is_correct: true }, { option_text: '3', is_correct: false }],
      }],
    })
  })

  it('explains in Hebrew everything that is missing, and sends nothing', async () => {
    await openForm()
    click('שמירת הבוחן')

    expect(screen.getByText('יש להזין כותרת לבוחן.')).toBeInTheDocument()
    expect(screen.getByText('יש להזין נוסח לשאלה.')).toBeInTheDocument()
    expect(screen.getByText('יש למלא לפחות שתי אפשרויות תשובה.')).toBeInTheDocument()
    expect(screen.getByText('יש לסמן תשובה נכונה אחת מבין האפשרויות שמולאו.')).toBeInTheDocument()
    expect(calls('POST')).toHaveLength(0)
  })

  it('does not accept spaces as text, or an empty option as the correct answer', async () => {
    await openForm()
    fillQuiz()
    type('כותרת הבוחן', '   ')
    click('הוספת אפשרות')
    fireEvent.click(screen.getByLabelText('אפשרות 3 היא התשובה הנכונה לשאלה 1'))
    click('שמירת הבוחן')

    expect(screen.getByText('יש להזין כותרת לבוחן.')).toBeInTheDocument()
    expect(screen.getByText('יש לסמן תשובה נכונה אחת מבין האפשרויות שמולאו.')).toBeInTheDocument()
    expect(calls('POST')).toHaveLength(0)
  })

  it('adds and removes questions and options, and marks one correct answer', async () => {
    await openForm()
    fillQuiz()
    expect(screen.queryByRole('button', { name: 'הסרת שאלה 1' })).not.toBeInTheDocument()
    click('הוספת שאלה')
    click('הסרת שאלה 1')
    expect(screen.getByLabelText('נוסח השאלה')).toHaveValue('') // the second question is the one that stayed

    const question = within(screen.getByRole('group', { name: 'שאלה 1' }))
    fireEvent.click(question.getByRole('button', { name: 'הוספת אפשרות' }))
    fireEvent.click(screen.getByLabelText('אפשרות 1 היא התשובה הנכונה לשאלה 1'))
    fireEvent.click(screen.getByLabelText('אפשרות 3 היא התשובה הנכונה לשאלה 1'))
    expect(question.getAllByRole('radio').map(radio => radio.checked)).toEqual([false, false, true])
    click('הסרת אפשרות 3 משאלה 1')
    expect(question.getAllByRole('radio').map(radio => radio.checked)).toEqual([false, false])
    expect(question.queryByRole('button', { name: /הסרת אפשרות/ })).not.toBeInTheDocument()
  })

  it.each([
    [[503, { detail: 'Supabase is not configured' }], /השירות אינו זמין כרגע/],
    [[403, { detail: 'x' }], /אין לך הרשאה/],
    [new Error('network'), /לא התקבל אישור שהפעולה נשמרה/],
    [[201, {}], /לא התקבל אישור שהפעולה נשמרה/],
  ])('keeps the typed quiz when saving fails (%#)', async (reply, message) => {
    await openForm()
    fillQuiz()
    server['POST /course-1/quizzes'] = reply
    click('שמירת הבוחן')

    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.getByLabelText('כותרת הבוחן')).toHaveValue(' בוחן 1 ')
    expect(screen.getByLabelText('אפשרות 1 לשאלה 1')).toHaveValue('2')
    expect(screen.getByLabelText('אפשרות 1 היא התשובה הנכונה לשאלה 1')).toBeChecked()
  })
})

describe('the quizzes screen', () => {
  it('opens a saved quiz again with its questions and the correct answer', async () => {
    server['GET /course-1/quizzes'] = [200, [saved]]
    render(<QuizzesSection session={lecturer} />)
    fireEvent.click(await screen.findByRole('button', { name: 'הצגת השאלות' }))

    expect(await screen.findByText('כמה זה 1+1?')).toBeInTheDocument()
    expect(screen.getByText('(תשובה נכונה)').closest('li')).toHaveTextContent('2')
    click('הסתרת השאלות')
    expect(screen.queryByText('כמה זה 1+1?')).not.toBeInTheDocument()
  })

  it('hides the form in a course where the user is a student, and from student accounts', async () => {
    const { unmount } = render(<QuizzesSection session={lecturer} />)
    fireEvent.change(await screen.findByLabelText('קורס:'), { target: { value: 'course-2' } })
    expect(screen.queryByLabelText('כותרת הבוחן')).not.toBeInTheDocument()
    unmount()

    render(<QuizzesSection session={student} />)
    await screen.findByLabelText('קורס:')
    expect(screen.queryByLabelText('כותרת הבוחן')).not.toBeInTheDocument()
  })

  it('offers a retry when the courses or the quizzes cannot be loaded', async () => {
    const mine = server['GET /mine']
    server['GET /mine'] = [503, {}]
    server['GET /course-1/quizzes'] = [502, {}]
    render(<QuizzesSection session={lecturer} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')

    server['GET /mine'] = mine
    click('ניסיון חוזר')
    expect(await screen.findByLabelText('כותרת הבוחן')).toBeInTheDocument()
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')

    server['GET /course-1/quizzes'] = [200, []]
    click('ניסיון חוזר')
    expect(await screen.findByText('עדיין אין בחנים בקורס זה.')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })
})
