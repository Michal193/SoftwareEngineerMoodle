// Answering a quiz (US 67) and its grade (US 68). The server knows the student from her access token,
// so no request holds a student ID.
import { SERVICES } from '../../api.js'
import { auth } from './coursesApi.js'
import { NOT_CONFIRMED, requestJson, ServiceError, UNAVAILABLE } from './serviceErrors.js'

const url = (courseId, quizId, action) =>
  `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/quizzes/${encodeURIComponent(quizId)}/${action}`

const send = (method, body, accessToken) => ({
  method,
  headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
  body: JSON.stringify(body),
})

export const isAlreadySubmitted = error => error.detail === 'Quiz was already submitted'
export const isClosed = error => error.detail === 'Quiz is not open now'

// The questions without the correct answers, and the answers that are already saved.
export async function takeQuiz(courseId, quizId, accessToken) {
  const quiz = await requestJson(url(courseId, quizId, 'take'), { headers: auth(accessToken) })
  if (!Array.isArray(quiz?.questions) || !quiz.answers) throw new ServiceError(UNAVAILABLE)
  return quiz
}

// answers: { questionId: optionId }. Questions that are not sent keep their saved answer.
export async function saveAnswers(courseId, quizId, answers, accessToken) {
  const saved = await requestJson(url(courseId, quizId, 'answers'), send('PUT', { answers }, accessToken))
  if (!saved?.saved_at) throw new ServiceError(NOT_CONFIRMED)
  return saved
}

export async function submitQuiz(courseId, quizId, answers, accessToken) {
  const receipt = await requestJson(url(courseId, quizId, 'submit'), send('POST', { answers }, accessToken))
  if (!receipt?.submitted_at) throw new ServiceError(NOT_CONFIRMED)
  return receipt
}

// The student's own grade, or only { results_published: false } before the results are published.
export async function getMyGrade(courseId, quizId, accessToken) {
  const grade = await requestJson(url(courseId, quizId, 'grade'), { headers: auth(accessToken) })
  const hasScore = Number.isFinite(grade?.score) && Number.isFinite(grade?.max_score)
  if (typeof grade?.results_published !== 'boolean' || (grade.results_published && !hasScore)) {
    throw new ServiceError(UNAVAILABLE)
  }
  return grade
}

// Only for the course staff, after the quiz closed.
export async function publishResults(courseId, quizId, accessToken) {
  const results = await requestJson(url(courseId, quizId, 'results/publish'), {
    method: 'PATCH', headers: auth(accessToken),
  })
  if (!results?.results_published) throw new ServiceError(NOT_CONFIRMED)
  return results
}
