// AB#323: asks backend-core which role the signed-in user has right now.
import { SERVICES } from '../../api.js'
import { ALL_ROLES } from './permissions.js'

// How often the role is checked while the user is signed in.
export const ROLE_CHECK_MS = 60_000

/** Returns { role }, { ended: true } when the user may no longer be signed in,
 * or null when the answer is unclear. Then nothing changes: a short outage must not sign anyone out. */
export async function fetchMyRole(accessToken, signal) {
  try {
    const response = await fetch(`${SERVICES.core}/api/core/me/role`, {
      headers: { Authorization: `Bearer ${accessToken}` }, cache: 'no-store', signal,
    })
    // 403 = the account is not active, or it has no valid role.
    if ([401, 403].includes(response.status)) return { ended: true }
    if (!response.ok) return null
    const { role } = await response.json()
    return ALL_ROLES.includes(role) ? { role } : null
  } catch {
    return null
  }
}
