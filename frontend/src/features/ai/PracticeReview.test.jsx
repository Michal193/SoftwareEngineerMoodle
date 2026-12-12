// Tests for PracticeReview + practiceApi (tasks 192 / 197). Run with: npm test (inside frontend/)
import { render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import PracticeReview from './PracticeReview.jsx'

const okResponse = data => ({ ok: true, status: 200, json: async () => data })

afterEach(() => vi.unstubAllGlobals())

it('sends the answers to backend-ai and shows the wrong answers with their explanation', async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    okResponse({
      wrongAnswers: [
        {
          questionId: 'q1',
          questionText: 'מהי בירת ישראל?',
          studentAnswer: 'תל אביב',
          correctAnswer: 'ירושלים',
          explanation: 'ירושלים היא בירת ישראל.',
        },
      ],
    }),
  )
  vi.stubGlobal('fetch', fetchMock)

  render(<PracticeReview practiceId="p1" answers={{ q1: 'תל אביב' }} accessToken="test-token" />)

  expect(screen.getByRole('status')).toHaveTextContent('טוען תוצאות')
  expect(await screen.findByText(/ירושלים היא בירת ישראל\./)).toBeInTheDocument()

  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/ai\/practice\/review$/)
  expect(options.method).toBe('POST')
  expect(options.headers.Authorization).toBe('Bearer test-token')
  expect(JSON.parse(options.body)).toEqual({
    practice_id: 'p1',
    answers: [{ question_id: 'q1', answer: 'תל אביב' }],
  })
})

it('shows the success message when the server returns no wrong answers', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(okResponse({ wrongAnswers: [] })))

  render(<PracticeReview practiceId="p1" answers={{ q1: '4' }} />)

  expect(await screen.findByText(/כל הכבוד/)).toBeInTheDocument()
})

it('shows an error message when the server answers with an error', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 502, json: async () => ({}) }))

  render(<PracticeReview practiceId="p1" answers={{ q1: '4' }} />)

  expect(await screen.findByRole('alert')).toHaveTextContent('אירעה שגיאה בטעינת התוצאות')
})

it('shows an error message when the server cannot be reached', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

  render(<PracticeReview practiceId="p1" answers={{ q1: '4' }} />)

  expect(await screen.findByRole('alert')).toHaveTextContent('אירעה שגיאה בטעינת התוצאות')
})

it('shows the fallback text when the AI explanation is missing', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      okResponse({
        wrongAnswers: [
          { questionId: 'q1', questionText: '2+2?', studentAnswer: '5', correctAnswer: '4', explanation: null },
        ],
      }),
    ),
  )

  render(<PracticeReview practiceId="p1" answers={{ q1: '5' }} />)

  expect(await screen.findByText(/לא ניתן היה להפיק הסבר/)).toBeInTheDocument()
})
