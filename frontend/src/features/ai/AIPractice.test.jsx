import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AIPractice from './AIPractice.jsx'

const catalog = [{
  id: 'software',
  title: 'הנדסת תוכנה',
  topics: [{ id: 'requirements', title: 'דרישות ובדיקות' }],
}]
const questions = Array.from({ length: 10 }, (_, id) => ({
  id, question: `שאלת מבחן ${id}`, options: ['אפשרות א', 'אפשרות ב'],
}))

afterEach(() => vi.unstubAllGlobals())

it('starts an exam, keeps answers while navigating and displays private results', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'exam-1', questions }, { status: 201 }))
    .mockResolvedValueOnce(Response.json({
      correct: 1, total: 10, percentage: 10,
      wrongAnswers: [{
        questionId: 1, questionText: 'שאלת מבחן 1', studentAnswer: '',
        correctAnswer: 'אפשרות א', explanation: 'הסבר מהחומר',
      }],
    }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('סוג התרגול'), { target: { value: 'exam' } })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))
  fireEvent.click(await screen.findByRole('radio', { name: 'אפשרות ב' }))
  fireEvent.click(screen.getByRole('button', { name: 'שאלה הבאה' }))
  expect(screen.getByText('שאלה 2 מתוך 10')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'שאלה קודמת' }))
  expect(screen.getByRole('radio', { name: 'אפשרות ב' })).toBeChecked()
  fireEvent.click(screen.getByRole('button', { name: 'הגשת תשובות' }))
  expect(await screen.findByText('1 מתוך 10 תשובות נכונות · 10%')).toBeVisible()
  expect(screen.getByText('הסבר מהחומר')).toBeVisible()
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({
    course_id: 'software', topic_id: null, mode: 'exam',
  })
  expect(JSON.parse(fetcher.mock.calls[2][1].body).answers).toEqual([1, ...Array(9).fill(null)])
})

it('displays rate limiting during topic practice and allows retry', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(new Response(null, { status: 429 }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  const button = screen.getByRole('button', { name: 'יצירת שאלות' })
  expect(button).toBeDisabled()
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })
  fireEvent.click(button)
  expect(await screen.findByRole('alert')).toHaveTextContent('מגבלת בקשות התרגול')
  expect(button).toBeEnabled()
})

it.each([
  ['basic', { course_id: 'software', topic_id: 'requirements', mode: 'practice', detail_level: 'basic' }],
  ['standard', { course_id: 'software', topic_id: 'requirements', mode: 'practice' }],
  ['detailed', { course_id: 'software', topic_id: 'requirements', mode: 'practice', detail_level: 'detailed' }],
])('allows choosing course, topic and %s detail level when starting practice', async (level, expectedBody) => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: `practice-${level}`, questions: questions.slice(0, 5) }, { status: 201 }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  const detailSelect = screen.getByLabelText('רמת פירוט')
  expect(detailSelect).toHaveValue('standard')
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })
  fireEvent.change(detailSelect, { target: { value: level } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))
  expect(await screen.findByText('שאלה 1 מתוך 5')).toBeVisible()
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual(expectedBody)
  })

it('tracks answered count, allows changing answers and disables navigation at boundaries', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json({ id: 'exam-2', questions }, { status: 201 }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('סוג התרגול'), { target: { value: 'exam' } })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))

  expect(await screen.findByText('שאלה 1 מתוך 10')).toBeVisible()
  expect(screen.getByText('נענו 0 מתוך 10 שאלות')).toBeVisible()
  expect(screen.getByRole('button', { name: 'שאלה קודמת' })).toBeDisabled()

  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות א' }))
  expect(screen.getByText('נענו 1 מתוך 10 שאלות')).toBeVisible()
  fireEvent.click(screen.getByRole('radio', { name: 'אפשרות ב' }))
  expect(screen.getByText('נענו 1 מתוך 10 שאלות')).toBeVisible()
  expect(screen.getByRole('radio', { name: 'אפשרות ב' })).toBeChecked()

  for (let i = 0; i < 9; i++) {
    fireEvent.click(screen.getByRole('button', { name: 'שאלה הבאה' }))
  }
  expect(screen.getByText('שאלה 10 מתוך 10')).toBeVisible()
  expect(screen.getByRole('button', { name: 'שאלה הבאה' })).toBeDisabled()
})

it('shows a loader while generating practice questions, prevents duplicate requests and displays the questions', async () => {
  let resolveAttempt
  const pendingAttempt = new Promise(resolve => { resolveAttempt = resolve })
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockReturnValueOnce(pendingAttempt)
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })

  const startButton = screen.getByRole('button', { name: 'יצירת שאלות' })
  fireEvent.click(startButton)

  const loader = await screen.findByText('מייצר שאלות…')
  expect(loader).toBeVisible()
  expect(loader).toHaveAttribute('role', 'status')
  expect(loader).toHaveAttribute('aria-busy', 'true')
  expect(startButton).toBeDisabled()
  expect(screen.getByLabelText('קורס')).toBeDisabled()
  expect(screen.getByLabelText('נושא')).toBeDisabled()

  fireEvent.click(startButton)
  expect(fetcher).toHaveBeenCalledTimes(2)
  expect(fetcher.mock.calls[1][0]).toMatch(/\/api\/ai\/practice\/attempts$/)
  expect(fetcher.mock.calls[1][1]).toMatchObject({
    method: 'POST',
    headers: {
      Authorization: 'Bearer student',
      'Content-Type': 'application/json',
    },
  })

  resolveAttempt(Response.json({ id: 'practice-loaded', questions: questions.slice(0, 5) }, { status: 201 }))

  expect(await screen.findByText('שאלה 1 מתוך 5')).toBeVisible()
  expect(screen.getByText('שאלת מבחן 0')).toBeVisible()
  expect(screen.getByRole('radio', { name: 'אפשרות א' })).toBeVisible()
  expect(screen.getByRole('radio', { name: 'אפשרות ב' })).toBeVisible()
  expect(screen.queryByText('מייצר שאלות…')).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'שאלה הבאה' }))
  expect(screen.getByText('שאלת מבחן 1')).toBeVisible()
})

it.each([
  ['server failure (502)', new Response(null, { status: 502 })],
  ['empty question list', Response.json({ id: 'empty-1', questions: [] }, { status: 201 })],
])('clears loader, displays an error on %s and allows retrying', async (_label, failedResponse) => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(failedResponse)
    .mockResolvedValueOnce(Response.json({ id: 'practice-retry', questions: questions.slice(0, 5) }, { status: 201 }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={vi.fn()} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })

  const startButton = screen.getByRole('button', { name: 'יצירת שאלות' })
  fireEvent.click(startButton)

  expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן ליצור את השאלות כרגע. אפשר לנסות שוב.')
  expect(screen.queryByText('מייצר שאלות…')).not.toBeInTheDocument()
  expect(startButton).toBeEnabled()

  fireEvent.click(startButton)
  expect(await screen.findByText('שאלה 1 מתוך 5')).toBeVisible()
  expect(screen.getByText('שאלת מבחן 0')).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it('notifies when the session expires while creating practice questions', async () => {
  const onSessionExpired = vi.fn()
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
  vi.stubGlobal('fetch', fetcher)
  render(<AIPractice session={{ access_token: 'student' }} onSessionExpired={onSessionExpired} />)
  await screen.findByRole('option', { name: 'הנדסת תוכנה' })
  fireEvent.change(screen.getByLabelText('קורס'), { target: { value: 'software' } })
  fireEvent.change(screen.getByLabelText('נושא'), { target: { value: 'requirements' } })
  fireEvent.click(screen.getByRole('button', { name: 'יצירת שאלות' }))

  await waitFor(() => expect(onSessionExpired).toHaveBeenCalledTimes(1))
})