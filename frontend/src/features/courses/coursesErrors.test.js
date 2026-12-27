// AB#281: errors of the courses service as the lecturer sees them.
import { afterEach, expect, it, vi } from 'vitest'
import { NOT_CONFIRMED, UNAVAILABLE } from './serviceErrors.js'
import { publishAssignment } from './assignmentsApi.js'
import { assignMaterialTopic, createTopic, getMaterials, getTopics, uploadMaterial } from './coursesApi.js'

afterEach(() => vi.unstubAllGlobals())

const answer = (body, status) =>
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(body, { status })))
const upload = () => uploadMaterial('c', { title: 't', topicId: '1', file: new Blob(['x']), accessToken: 'a' })
const publish = () => publishAssignment('c', { title: 't', instructions: 'i', due_date: 'd' })

it('explains a rejected file in Hebrew', async () => {
  answer({ detail: 'This file type is not allowed' }, 400)
  await expect(upload()).rejects.toThrow('סוג הקובץ אינו נתמך.')
})

it('confirms an upload only when the server returned the saved material', async () => {
  answer({ id: '1', title: 't' }, 201)
  await expect(upload()).resolves.toEqual({ id: '1', title: 't' })
  answer({}, 201)
  await expect(upload()).rejects.toThrow(NOT_CONFIRMED)
})

it('does not accept an answer that is not a list', async () => {
  answer({ rows: [] }, 200)
  await expect(getTopics('c')).rejects.toThrow(UNAVAILABLE)
  await expect(getMaterials('c')).rejects.toThrow(UNAVAILABLE)
})

it('sends topic changes to the courses service', async () => {
  vi.stubGlobal('fetch', vi.fn(async url => Response.json(url.endsWith('/topics')
    ? { id: '1', title: 'נושא' } : { id: 'm', topic_id: '1' })))
  await createTopic('c', 'נושא')
  await assignMaterialTopic('m', '1')
  expect(fetch.mock.calls.map(([url, { method }]) => [method, url.replace(/.*\/api/, '')])).toEqual([
    ['POST', '/courses/c/topics'], ['PATCH', '/courses/materials/m/topic']])
})

it.each([['cut off', '{'], ['empty', ''], ['without the saved row', '{}'], ['a list', '[]']])(
  'does not confirm a topic change when the answer is %s', async (_name, body) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status: 201 })))
    await expect(createTopic('c', 'נושא')).rejects.toThrow(NOT_CONFIRMED)
    await expect(assignMaterialTopic('m', '1')).rejects.toThrow(NOT_CONFIRMED)
  })

it('does not confirm an assignment to a different topic', async () => {
  answer({ id: 'm', topic_id: '2' }, 200)
  await expect(assignMaterialTopic('m', '1')).rejects.toThrow(NOT_CONFIRMED)
})

it('names the wrong assignment fields instead of the raw validation answer', async () => {
  answer({ detail: [{ loc: ['body', 'due_date'], msg: 'Input should be a valid datetime' }] }, 422)
  await expect(publish()).rejects.toThrow('יש לתקן את השדות: מועד הגשה.')
  answer({ detail: 'title must not be blank' }, 422)
  await expect(publish()).rejects.toThrow('הבקשה לא תקינה. בדקו את פרטי המטלה ונסו שוב.')
})

it('confirms a published assignment only when the server returned it', async () => {
  answer({ id: 'a1' }, 201)
  await expect(publish()).resolves.toEqual({ assignment: { id: 'a1' }, notice: '' })
  answer({}, 201)
  await expect(publish()).rejects.toThrow(NOT_CONFIRMED)
})

it('keeps the temporary local preview until Core authentication is connected', async () => {
  answer({ detail: 'Lecturer authentication is not configured' }, 503)
  expect((await publish()).notice).toContain('לתצוגה זמנית בלבד')
})
