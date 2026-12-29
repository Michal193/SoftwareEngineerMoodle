// US 56: the guidelines file of one assignment, with a download button.
import { useState } from 'react'
import { downloadFile } from './fileDownload.js'
import { ServiceError } from './serviceErrors.js'

export default function AssignmentGuidelines({ assignment, accessToken }) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function handleDownload() {
    setError('')
    setLoading(true)
    try {
      const path = [assignment.course_id, 'assignments', assignment.id].map(encodeURIComponent).join('/')
      await downloadFile(`/api/courses/${path}/guidelines/download`, accessToken)
    } catch (requestError) {
      setError(requestError instanceof ServiceError ? requestError.message : 'הורדת הקובץ נכשלה.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <p>
      קובץ הנחיות: {assignment.guidelines_file_name}{' '}
      <button type="button" onClick={handleDownload} disabled={loading}>
        {loading ? 'מוריד...' : 'הורדת הנחיות'}
      </button>
      {error && <span role="alert"> {error}</span>}
    </p>
  )
}
