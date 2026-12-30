// Quizzes of a course (US 59). The address and field names follow the quiz routes of backend-courses.
import { SERVICES } from '../../api.js'
import { auth, requestArray } from './coursesApi.js'
import { NOT_CONFIRMED, requestJson, ServiceError, UNAVAILABLE } from './serviceErrors.js'

const quizzesPath = courseId => `/api/courses/${encodeURIComponent(courseId)}/quizzes`
const quizUrl = (courseId, quizId) =>
  `${SERVICES.courses}${quizzesPath(courseId)}/${encodeURIComponent(quizId)}`

// All the quizzes of the course, also drafts. Only for the course staff.
export function getQuizzes(courseId, accessToken) {
  return requestArray(quizzesPath(courseId), accessToken)
}

// One quiz with its questions and correct answers. Only for the course staff.
export async function getQuiz(courseId, quizId, accessToken) {
  const quiz = await requestJson(quizUrl(courseId, quizId), { headers: auth(accessToken) })
  if (!quiz?.id || !Array.isArray(quiz.questions)) throw new ServiceError(UNAVAILABLE)
  return quiz
}

export async function createQuiz(courseId, quiz, accessToken) {
  const saved = await requestJson(`${SERVICES.courses}${quizzesPath(courseId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
    body: JSON.stringify(quiz),
  })
  if (!saved?.id) throw new ServiceError(NOT_CONFIRMED) // only an answer with an ID confirms the save
  return saved
}

// Publishes the quiz, or changes the window of a published one. The times are ISO strings in UTC.
export async function publishQuiz(courseId, quizId, { opensAt, closesAt }, accessToken) {
  const quiz = await requestJson(`${quizUrl(courseId, quizId)}/publish`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
    body: JSON.stringify({ opens_at: opensAt, closes_at: closesAt }),
  })
  if (!quiz?.is_published) throw new ServiceError(NOT_CONFIRMED)
  return quiz
}

// The published quizzes, for every member of the course. `status` follows the clock of the server.
export function getPublishedQuizzes(courseId, accessToken) {
  return requestArray(`${quizzesPath(courseId)}/published`, accessToken)
}
