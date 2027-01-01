// AB#325 (US 99): every API module answers a 403 with the same Hebrew message.
import { afterEach, expect, it, vi } from 'vitest'
import { NO_PERMISSION } from './noPermission.js'
import { searchUsers } from './features/core/adminApi.js'
import { getManagedCourses } from './features/courses/courseAdminApi.js'
import { requestJson } from './features/courses/serviceErrors.js'
import { fetchAssignmentSubmissions } from './features/courses/submissionsApi.js'
import { listFeedback } from './features/ai/feedbackApi.js'
import { prepareSubmission } from './features/ai/initialReviewApi.js'
import { profileRequest } from './features/auth/profile.js'

afterEach(() => vi.unstubAllGlobals())
const session = { access_token: 't' }

it.each([
  ['users', () => searchUsers(session, '')],
  ['course management', () => getManagedCourses(session)],
  ['courses', () => requestJson('http://courses.test')],
  ['submissions', () => fetchAssignmentSubmissions({ courseId: 'c', assignmentId: 'a', accessToken: 't' })],
  ['feedback', () => listFeedback('draft', 't')],
  ['initial review', () => prepareSubmission('s', 't')],
  ['profile', () => profileRequest('http://core.test', 't', undefined, { fetcher: fetch })],
])('%s', async (_, request) => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Not authorized' }, { status: 403 })))
  await expect(request()).rejects.toThrow(NO_PERMISSION)
})
