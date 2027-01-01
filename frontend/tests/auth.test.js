import test from 'node:test'
import assert from 'node:assert/strict'
import { login, INVALID_CREDENTIALS, UNAVAILABLE } from '../src/features/auth/login.js'
import { register, validPassword, REGISTRATION_NOTICE } from '../src/features/auth/register.js'
import { profileRequest } from '../src/features/auth/profile.js'

const session = { access_token: 'test-only-token', token_type: 'bearer', expires_in: 3600,
  user: { id: 'test-id', username: 'test', role: 'student' } }
const response = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body })
const root = 'http://example.invalid'

test('login trims username and preserves password', async () => {
  assert.deepEqual(await login(root, ' test ', ' untouched ', async (url, options) => {
    assert.equal(url, `${root}/api/core/auth/login`)
    assert.deepEqual(JSON.parse(options.body), { username: 'test', password: ' untouched ' })
    return response(200, session)
  }), session)
})
for (const status of [401, 403]) test(`credential error ${status} stays generic`, async () => {
  await assert.rejects(login(root, 'test', 'wrong', async () => response(status, {})), { message: INVALID_CREDENTIALS })
})
test('unassigned role is distinct from credential failure', async () => {
  await assert.rejects(login(root, 'test', 'test', async () => response(403, { detail: { code: 'ROLE_NOT_ASSIGNED' } })), /טרם הוגדר תפקיד/)
})
for (const [name, body] of [['missing', {}], ['expired', { ...session, expires_in: 0 }],
  ['invalid role', { ...session, user: { ...session.user, role: 'untrusted' } }]]) {
  test(`${name} session cannot count as login success`, async () => {
    await assert.rejects(login(root, 'test', 'test', async () => response(200, body)), { message: UNAVAILABLE })
  })
}
test('network failure never exposes provider text', async () => {
  await assert.rejects(login(root, 'test', 'test', async () => { throw new Error('private upstream text') }), { message: UNAVAILABLE })
})
test('cancellation remains cancellation', async () => {
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(login(root, 'test', 'test', async () => { throw controller.signal.reason }, controller.signal), { name: 'AbortError' })
})
for (const pw of ['short1', 'abcdefgh', '12345678']) test(`reject weak password ${pw}`, () => {
  assert.equal(validPassword(pw), false)
})
test('password policy supports Hebrew letters', () => {
  assert.equal(validPassword('אבגדהוז1'), true)
  assert.equal(validPassword('testing123'), true)
})
test('register accepted returns generic notice', async () => {
  assert.equal(await register(root, ' Test ', ' User ', '012345678', ' test@example.com ', 'testing123', async (url, options) => {
    assert.deepEqual(JSON.parse(options.body), { first_name: 'Test', last_name: 'User', national_id: '012345678', email: 'test@example.com', password: 'testing123' })
    return response(202, { status: 'accepted' })
  }), REGISTRATION_NOTICE)
})
for (const status of [200, 422, 503]) test(`registration ${status} cannot report acceptance`, async () => {
  await assert.rejects(register(root, 'Test', 'User', '012345678', 'test@example.com', 'testing123', async () => response(status, { status: 'accepted' })))
})
test('profile PATCH sends only mobile, filters extra response fields', async () => {
  const profile = { full_name: 'Test', national_id: 'test-only-id', academic_email: 'test@example.com', mobile: '0501234567' }
  const result = await profileRequest(root, 'test-only-token', '0501234567', { fetcher: async (url, options) => {
    assert.equal(options.method, 'PATCH')
    assert.equal(options.headers.Authorization, 'Bearer test-only-token')
    assert.deepEqual(JSON.parse(options.body), { mobile: '0501234567' })
    return response(200, { ...profile, role: 'admin' })
  } })
  assert.deepEqual(result, profile)
})
test('expired session has actionable error code', async () => {
  await assert.rejects(profileRequest(root, 'test-only-token', undefined, { fetcher: async () => response(401, {}) }), { code: 'SESSION_EXPIRED' })
})
test('profile of a deactivated account explains the block', async () => {
  await assert.rejects(profileRequest(root, 'test-only-token', undefined, {
    fetcher: async () => response(403, { detail: { code: 'ACCOUNT_INACTIVE' } }),
  }), { message: 'חשבונך נחסם, פנה למזכירות', code: 'SESSION_EXPIRED' })
})
test('profile failure never produces save success', async () => {
  await assert.rejects(profileRequest(root, 'test-only-token', '0501234567', { fetcher: async () => response(503, {}) }))
})

for (const body of ['private upstream text', 42, true, null, []]) {
  test(`malformed profile ${JSON.stringify(body)} returns safe error`, async () => {
    await assert.rejects(profileRequest(root, 'test-only-token', undefined, {
      fetcher: async () => response(200, body),
    }), { message: 'שירות הפרופיל אינו זמין כרגע. נסו שוב מאוחר יותר.' })
  })
}
