import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AIPractice from './AIPractice.jsx'

const catalog = [{
  id: 'software',
  title: 'הנדסת תוכנה',
  topics: [{ id: 'requirements', title: 'דרישות ובדיקות' }],
}]

const examQuestions = Array.from({ length: 10 }, (_, id) => ({
  id,
  question: `שאלת סימולציה ${id + 1}`,
  options: ['אפשרות א', 'אפשרות ב', 'אפשרות ג', 'אפשרות ד'],
}))

afterEach(() => vi.unstubAllGlobals())

async function startExamSimulation(fetcher) {
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('סוג התרגול'), { target: { value: 'exam' } })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))
  await screen.findByText('שאלה 1 מתוך 10')
}

it.each([
  [10, 100, []],
  [7, 70, [{
    questionId: 7,
    questionText: 'שאלת סימולציה 8',
    studentAnswer: 'אפשרות א',
    correctAnswer: 'אפשרות ג',
    explanation: 'הסבר לשאלה 8',
  }]],
  [0, 0, [{
    questionId: 0,
    questionText: 'שאלת סימולציה 1',
    studentAnswer: '',
    correctAnswer: 'אפשרות ג',
    explanation: 'הסבר לשאלה 1',
  }]],
])('displays private exam simulation summary for %i/10 (%i%%)', async (correct, percentage, wrongAnswers) => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'exam-score', questions: examQuestions }, { status: 201 }))
    .mockResolvedValueOnce(Response.json({ correct, total: 10, percentage, wrongAnswers }))

  await startExamSimulation(fetcher)

  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות ג' }))
  fireEvent.click(screen.getByRole('button', { name: 'הגשת תשובות' }))

  expect(await screen.findByText('תוצאות סימולציית מבחן')).toBeVisible()
  expect(screen.getByText(`${correct} מתוך 10 תשובות נכונות · ${percentage}%`)).toBeVisible()
  expect(screen.getByText('התוצאות מוצגות לך בלבד ואינן משפיעות על הציון הרשמי בקורס.')).toBeVisible()

  if (wrongAnswers.length === 0) {
    expect(screen.getByText('כל הכבוד! כל התשובות נכונות.')).toBeVisible()
  } else {
    expect(screen.getByText('שאלות שענית עליהן בצורה שגויה')).toBeVisible()
    expect(screen.getByText(wrongAnswers[0].questionText)).toBeVisible()
  }
})

it('resets the exam simulation cleanly and hides previous results when starting over', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'exam-first', questions: examQuestions }, { status: 201 }))
    .mockResolvedValueOnce(Response.json({ correct: 10, total: 10, percentage: 100, wrongAnswers: [] }))
    .mockResolvedValueOnce(Response.json({ id: 'exam-second', questions: examQuestions }, { status: 201 }))

  await startExamSimulation(fetcher)

  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות א' }))
  fireEvent.click(screen.getByRole('button', { name: 'הגשת תשובות' }))
  expect(await screen.findByText('10 מתוך 10 תשובות נכונות · 100%')).toBeVisible()

  fireEvent.click(screen.getByRole('button', { name: 'תרגול חדש' }))
  expect(screen.queryByText('תוצאות סימולציית מבחן')).not.toBeInTheDocument()
  expect(screen.queryByText('10 מתוך 10 תשובות נכונות · 100%')).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))
  expect(await screen.findByText('שאלה 1 מתוך 10')).toBeVisible()
  expect(screen.getByText('נענו 0 מתוך 10 שאלות')).toBeVisible()
})