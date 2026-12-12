// Connects PracticeResults (task 192) to the review endpoint of backend-ai (task 197).
// Use it on the page that shows the result of a submitted practice:
//   <PracticeReview practiceId="p1" answers={{ q1: '4', q2: 'Paris' }} accessToken={token} />
// answers = { [questionId]: studentAnswer }, taken from the screen where the student answered.
import { useEffect, useState } from 'react'
import PracticeResults from './PracticeResults.jsx'
import { fetchPracticeResults } from './practiceApi.js'

export default function PracticeReview({ practiceId, answers, accessToken }) {
  const [results, setResults] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')

  // The answers object is a new object on every render of the parent: depend on its content.
  const answersKey = JSON.stringify(answers ?? {})

  useEffect(() => {
    const controller = new AbortController()
    setIsLoading(true)
    setError('')
    setResults(null)

    fetchPracticeResults(practiceId, JSON.parse(answersKey), accessToken, controller.signal)
      .then(data => setResults(data))
      .catch(e => {
        if (e.name !== 'AbortError') setError(String(e.message || e))
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false)
      })

    return () => controller.abort()
  }, [practiceId, answersKey, accessToken])

  return <PracticeResults results={results} isLoading={isLoading} error={error} />
}
