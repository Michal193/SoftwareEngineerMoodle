// US 52: gets a short-lived link from backend-courses, then the file itself, and saves it.
// path - an endpoint that answers { download_url, file_name }. Returns the name of the saved file.
import { SERVICES } from '../../api.js'
import { auth } from './coursesApi.js'
import { requestJson, ServiceError, UNAVAILABLE } from './serviceErrors.js'

const MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024 // the same limit as in the upload
const FILE_TIMEOUT_MS = 120000 // up to 25MB, also on a slow connection
const DOWNLOAD_FAILED = 'הורדת הקובץ נכשלה. נסו שוב.'

function saveBlob(blob, fileName) {
  const blobUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000)
}

export async function downloadFile(path, accessToken) {
  const link = await requestJson(`${SERVICES.courses}${path}`, { headers: auth(accessToken) })
  if (!link?.download_url || !link.file_name) throw new ServiceError(UNAVAILABLE)

  let blob
  try {
    // A signed Supabase link: the user's token must not be sent there.
    const response = await fetch(link.download_url, { signal: AbortSignal.timeout(FILE_TIMEOUT_MS) })
    if (!response.ok) throw new Error(`storage answered ${response.status}`)
    blob = await response.blob()
  } catch {
    throw new ServiceError(DOWNLOAD_FAILED)
  }
  if (blob.size > MAX_FILE_SIZE_BYTES) throw new ServiceError('הקובץ גדול מהמותר (25MB).')
  saveBlob(blob, link.file_name)
  return link.file_name
}
