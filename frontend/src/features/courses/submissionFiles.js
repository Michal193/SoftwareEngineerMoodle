// US 116: loads submission files for the viewer, and keeps the nearby ones ready in memory.
// The files come straight from Supabase Storage through short-lived links, so moving between
// submissions adds no load to our own servers.
import { SERVICES } from '../../api.js'
import { auth } from './coursesApi.js'
import { requestJson, ServiceError } from './serviceErrors.js'

const FILE_TIMEOUT_MS = 30000
const LOAD_FAILED = 'טעינת הקובץ נכשלה. נסו שוב.'

// What the browser can display inside the page. Other types can only be downloaded.
export function fileKind(fileName) {
  if (!fileName) return 'none'
  if (/\.pdf$/i.test(fileName)) return 'pdf'
  if (/\.(txt|csv)$/i.test(fileName)) return 'text'
  return 'other'
}

async function fetchBytes(url) {
  // A signed Supabase link: the user's token must not be sent there.
  const response = await fetch(url, { signal: AbortSignal.timeout(FILE_TIMEOUT_MS) })
  if (!response.ok) throw new Error(`storage answered ${response.status}`)
  return response.arrayBuffer()
}

function decodeText(bytes) {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    return new TextDecoder('windows-1255').decode(bytes) // Hebrew files saved by older Windows programs
  }
}

export async function loadSubmissionFile(submission, accessToken) {
  const kind = fileKind(submission.file_name)
  if (kind === 'other' || kind === 'none') return { kind }

  let bytes
  try {
    if (!submission.file_url) throw new Error('no link')
    bytes = await fetchBytes(submission.file_url)
  } catch {
    // The links of the list expire after five minutes, so ask for a new one and try once more.
    const link = await requestJson(
      `${SERVICES.courses}/api/courses/submissions/${encodeURIComponent(submission.id)}/download`,
      { headers: auth(accessToken) },
    )
    try {
      bytes = await fetchBytes(link.download_url)
    } catch {
      throw new ServiceError(LOAD_FAILED)
    }
  }
  if (kind === 'text') return { kind, text: decodeText(bytes) }
  // The type is always set here, so a file that only pretends to be a PDF never runs as a web page.
  return { kind, url: URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' })) }
}

// Each file is requested once, also when it is asked for again while it is still loading.
export function createFileCache(load) {
  const files = new Map() // submission id -> promise of the loaded file

  function remove(id) {
    const file = files.get(id)
    files.delete(id)
    file?.then(({ url }) => url && URL.revokeObjectURL(url)).catch(() => {})
  }

  return {
    get(submission) {
      if (!files.has(submission.id)) {
        const file = load(submission)
        files.set(submission.id, file)
        // A failure is not kept, so that the next attempt really tries again.
        file.catch(() => files.get(submission.id) === file && files.delete(submission.id))
      }
      return files.get(submission.id)
    },
    // Frees the memory of the files that are no longer near the displayed one.
    keepOnly(submissions) {
      const ids = new Set(submissions.map(submission => submission.id))
      for (const id of [...files.keys()]) if (!ids.has(id)) remove(id)
    },
  }
}
