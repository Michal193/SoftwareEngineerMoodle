import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AIPractice from './AIPractice.jsx'

const catalog = [{
  id: 'software',
  title: 'הנדסת תוכנה',
  topics: [{ id: 'requirements', title: 'דרישות ובדיקות' }],
}]

const practiceQuestions = Array.from({ length: 5 }, (_, id) => ({
  id,
  question: `שאלת תרגול ${id + 1}`,
  options: ['אפשרות א', 'אפשרות ב', 'אפשרות ג', 'אפשרות ד'],
}))

afterEach(() => vi.unstubAllGlobals())

async function startTopicPractice(fetcher) {
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))
  await screen.findByText('שאלה 1 מתוך 5')
}

it('submits 5 entered answers, shows evaluation loader and displays all-correct feedback', async () => {
  let resolveSubmit
  const pendingSubmit = new Promise(resolve => { resolveSubmit = resolve })
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'practice-1', questions: practiceQuestions }, { status: 201 }))
    .mockReturnValueOnce(pendingSubmit)

  await startTopicPractice(fetcher)

  const chosenOptions = ['אפשרות א', 'אפשרות ב', 'אפשרות ג', 'אפשרות ד', 'אפשרות ב']
  for (let i = 0; i < chosenOptions.length; i++) {
    fireEvent.click(screen.getByRole('radio', { name: chosenOptions[i] }))
    if (i < chosenOptions.length - 1) {
      fireEvent.click(screen.getByRole('button', { name: 'שאלה הבאה' }))
    }
  }
  expect(screen.getByText('נענו 5 מתוך 5 שאלות')).toBeVisible()

  const submitButton = screen.getByRole('button', { name: 'הגשת תשובות' })
  fireEvent.click(submitButton)

  expect(await screen.findByText('בודק תשובות…')).toBeVisible()
  expect(submitButton).toBeDisabled()
  fireEvent.click(submitButton)
  expect(fetcher).toHaveBeenCalledTimes(3)
  expect(fetcher.mock.calls[2][0]).toMatch(/\/api\/ai\/practice\/attempts\/practice-1\/submit$/)
  expect(JSON.parse(fetcher.mock.calls[2][1].body)).toEqual({ answers: [0, 1, 2, 3, 1] })

  resolveSubmit(Response.json({ correct: 5, total: 5, percentage: 100, wrongAnswers: [] }))

  expect(await screen.findByText('תוצאות תרגול לפי נושא')).toBeVisible()
  expect(screen.getByText('5 מתוך 5 תשובות נכונות · 100%')).toBeVisible()
  expect(screen.getByText('כל הכבוד! כל התשובות נכונות.')).toBeVisible()
  expect(screen.queryByText('בודק תשובות…')).not.toBeInTheDocument()
})

it('displays feedback for wrong and unanswered questions including fallback when explanation is missing', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'practice-2', questions: practiceQuestions }, { status: 201 }))
    .mockResolvedValueOnce(Response.json({
      correct: 3,
      total: 5,
      percentage: 60,
      wrongAnswers: [
        {
          questionId: 0,
          questionText: 'שאלת תרגול 1',
          studentAnswer: 'אפשרות א',
          correctAnswer: 'אפשרות ב',
          explanation: 'הסבר מפורט מהמערכת',
        },
        {
          questionId: 1,
          questionText: 'שאלת תרגול 2',
          studentAnswer: '',
          correctAnswer: 'אפשרות ג',
          explanation: null,
        },
      ],
    }))

  await startTopicPractice(fetcher)

  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות א' }))
  fireEvent.click(screen.getByRole('button', { name: 'הגשת תשובות' }))

  expect(await screen.findByText('3 מתוך 5 תשובות נכונות · 60%')).toBeVisible()
  expect(JSON.parse(fetcher.mock.calls[2][1].body)).toEqual({ answers: [0, null, null, null, null] })
  expect(screen.getByText('שאלות שענית עליהן בצורה שגויה')).toBeVisible()
  expect(screen.getByText('התשובה שלך: אפשרות א')).toBeVisible()
  expect(screen.getByText('התשובה שלך: לא נענתה')).toBeVisible()
  expect(screen.getByText('התשובה הנכונה: אפשרות ב')).toBeVisible()
  expect(screen.getByText('התשובה הנכונה: אפשרות ג')).toBeVisible()
  expect(screen.getByText(/הסבר מפורט מהמערכת/)).toBeVisible()
  expect(screen.getByText(/לא ניתן היה להפיק הסבר כרגע\. תוצאות התרגול נשמרו\./)).toBeVisible()
})

it.each([
  ['server error (503)', new Response(null, { status: 503 })],
  ['malformed evaluation payload', Response.json({ status: 'ok' })],
])('preserves entered answers and allows retrying submission on %s', async (_label, failedResponse) => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'practice-3', questions: practiceQuestions }, { status: 201 }))
    .mockResolvedValueOnce(failedResponse)
    .mockResolvedValueOnce(Response.json({ correct: 5, total: 5, percentage: 100, wrongAnswers: [] }))

  await startTopicPractice(fetcher)

  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות ג' }))
  const submitButton = screen.getByRole('button', { name: 'הגשת תשובות' })
  fireEvent.click(submitButton)

  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לבדוק את התשובות כרגע. אפשר להגיש שוב.')
  expect(screen.getByRole('radio', { name: 'אפשרות ג' })).toBeChecked()
  expect(submitButton).toBeEnabled()

  fireEvent.click(submitButton)
  expect(await screen.findByText('5 מתוך 5 תשובות נכונות · 100%')).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it('shows an expired session error when submission returns 404', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'practice-4', questions: practiceQuestions }, { status: 201 }))
    .mockResolvedValueOnce(new Response(null, { status: 404 }))

  await startTopicPractice(fetcher)

  fireEvent.click(screen.getByRole('button', { name: 'הגשת תשובות' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('פג תוקף התרגול. אפשר להתחיל תרגול חדש.')
  expect(screen.getByRole('button', { name: 'תרגול חדש' })).toBeEnabled()
})