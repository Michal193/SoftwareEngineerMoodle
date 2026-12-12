// Calls backend-ai (task 197) to review a practice.
// answers = { [questionId]: studentAnswer }
// Returns { wrongAnswers: [...] } (the shape PracticeResults expects). Throws when the request fails.
import { SERVICES } from '../../api.js'

export async function fetchPracticeResults(practiceId, answers, accessToken, signal) {
  const response = await fetch(`${SERVICES.ai}/api/ai/practice/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${accessToken}` },
    signal,
    body: JSON.stringify({
      practice_id: String(practiceId),
      answers: Object.entries(answers).map(([questionId, answer]) => ({
        question_id: String(questionId),
        answer: String(answer ?? ''),
      })),
    }),
  })

  if (!response.ok) {
    throw new Error(`Practice review failed (${response.status})`)
  }
  return response.json()
}
