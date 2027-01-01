import { NO_PERMISSION } from '../../noPermission.js'
import { useId, useMemo, useState } from 'react'
import './AtRiskAlertsPanel.css'

const RISK_LEVELS = {
  high: { label: 'High risk', order: 0 },
  medium: { label: 'Medium risk', order: 1 },
  low: { label: 'Low risk', order: 2 },
}

function normalizeRiskLevel(value) {
  return typeof value === 'string' && Object.hasOwn(RISK_LEVELS, value.toLowerCase())
    ? value.toLowerCase()
    : null
}

function getUpdatedAt(alert) {
  const value = alert.updated_at || alert.timestamp
  if (typeof value !== 'string' || !value.trim()) return null
  const milliseconds = Date.parse(value)
  return Number.isFinite(milliseconds) ? milliseconds : null
}

function getCourseLabel(alert) {
  return alert.course_label || alert.course_name || alert.course_id || 'Course label unavailable'
}

function getReasonLabels(reasons) {
  if (!Array.isArray(reasons)) return []
  return reasons
    .map((reason) => {
      if (typeof reason === 'string') return reason
      if (!reason || typeof reason !== 'object') return ''
      return reason.description || reason.code || ''
    })
    .filter((reason) => typeof reason === 'string' && reason.trim())
}

function getErrorMessage(error) {
  const status = typeof error === 'object' && error !== null ? error.status : null
  if (status === 401) return 'Your session has expired. Sign in again to view risk alerts.'
  if (status === 403) return NO_PERMISSION
  if (status === 503) return 'Risk alerts are temporarily unavailable. Please try again.'
  return 'Risk alerts could not be loaded. Please try again.'
}

function formatUpdatedAt(alert) {
  const value = alert.updated_at || alert.timestamp
  const milliseconds = getUpdatedAt(alert)
  if (milliseconds === null) return null
  return {
    dateTime: new Date(milliseconds).toISOString(),
    label: new Date(milliseconds).toLocaleString(),
  }
}

function sortAlerts(alerts, severityFilter, sortBy) {
  return alerts
    .map((alert, index) => ({
      alert,
      index,
      riskLevel: normalizeRiskLevel(alert?.risk_level),
      updatedAt: getUpdatedAt(alert || {}),
    }))
    .filter(({ riskLevel }) => severityFilter === 'all' || riskLevel === severityFilter)
    .sort((left, right) => {
      if (sortBy === 'updated') {
        if (left.updatedAt === null && right.updatedAt !== null) return 1
        if (left.updatedAt !== null && right.updatedAt === null) return -1
        if (left.updatedAt !== right.updatedAt) {
          return (right.updatedAt || 0) - (left.updatedAt || 0)
        }
      } else {
        const leftOrder = RISK_LEVELS[left.riskLevel]?.order ?? 3
        const rightOrder = RISK_LEVELS[right.riskLevel]?.order ?? 3
        if (leftOrder !== rightOrder) return leftOrder - rightOrder
      }
      return left.index - right.index
    })
}

function AlertCard({ alert, riskLevel, onSelectAlert }) {
  const studentId =
    typeof alert.student_id === 'string' && alert.student_id.trim()
      ? alert.student_id
      : 'Student ID unavailable'
  const studentName =
    typeof alert.student_name === 'string' && alert.student_name.trim()
      ? alert.student_name
      : 'Student'
  const reasonLabels = getReasonLabels(alert.reasons)
  const updatedAt = formatUpdatedAt(alert)
  const severity = RISK_LEVELS[riskLevel]

  return (
    <article
      className={`risk-alert-card risk-alert-card--${riskLevel || 'unknown'}`}
      aria-label={`Risk alert for ${studentId}`}
    >
      <div className="risk-alert-card__top">
        <span
          className={`risk-alert-badge risk-alert-badge--${riskLevel || 'unknown'}`}
          aria-label={severity?.label || 'Unknown risk level'}
        >
          {severity?.label || 'Unknown risk'}
        </span>
        {updatedAt && (
          <time className="risk-alert-updated" dateTime={updatedAt.dateTime}>
            Updated {updatedAt.label}
          </time>
        )}
      </div>

      <div className="risk-alert-identity">
        <h3>{studentName}</h3>
        <p>
          <span className="risk-alert-field-label">Student ID:</span> {studentId}
        </p>
      </div>

      <p className="risk-alert-course">
        <span className="risk-alert-field-label">Course:</span> {getCourseLabel(alert)}
      </p>

      <div className="risk-alert-reasons">
        <h4>Reasons for intervention</h4>
        {reasonLabels.length > 0 ? (
          <ul>
            {reasonLabels.map((reason, index) => (
              <li key={`${reason}-${index}`}>{reason}</li>
            ))}
          </ul>
        ) : (
          <p>No reason details provided.</p>
        )}
      </div>

      {onSelectAlert && (
        <button
          className="risk-alert-review"
          type="button"
          onClick={() => onSelectAlert(alert)}
        >
          Review alert
        </button>
      )}
    </article>
  )
}

export default function AtRiskAlertsPanel({
  alerts = [],
  loading = false,
  error = null,
  onRetry,
  onSelectAlert,
}) {
  const headingId = useId()
  const [severityFilter, setSeverityFilter] = useState('all')
  const [sortBy, setSortBy] = useState('severity')
  const alertList = Array.isArray(alerts) ? alerts : []
  const visibleAlerts = useMemo(
    () => sortAlerts(alertList, severityFilter, sortBy),
    [alertList, severityFilter, sortBy],
  )

  return (
    <section
      className="risk-alerts-panel"
      aria-labelledby={headingId}
      aria-busy={loading}
    >
      <header className="risk-alerts-panel__header">
        <div>
          <p className="risk-alerts-eyebrow">Instructor dashboard</p>
          <h2 id={headingId}>Students needing intervention</h2>
          <p className="risk-alerts-intro">
            Review students flagged by the academic risk assessment.
          </p>
        </div>
        {!loading && !error && alertList.length > 0 && (
          <span className="risk-alerts-count" aria-label={`${visibleAlerts.length} alerts shown`}>
            {visibleAlerts.length} {visibleAlerts.length === 1 ? 'alert' : 'alerts'}
          </span>
        )}
      </header>

      {loading ? (
        <p className="risk-alerts-status" role="status">
          Loading risk alerts...
        </p>
      ) : error ? (
        <div className="risk-alerts-error" role="alert">
          <p>{getErrorMessage(error)}</p>
          {onRetry && (
            <button type="button" className="risk-alert-retry" onClick={onRetry}>
              Try again
            </button>
          )}
        </div>
      ) : alertList.length === 0 ? (
        <p className="risk-alerts-empty" role="status">
          No students currently flagged at risk
        </p>
      ) : (
        <>
          <div className="risk-alerts-controls">
            <label>
              Filter by risk level
              <select
                value={severityFilter}
                onChange={(event) => setSeverityFilter(event.target.value)}
              >
                <option value="all">All levels</option>
                <option value="high">High risk</option>
                <option value="medium">Medium risk</option>
                <option value="low">Low risk</option>
              </select>
            </label>
            <label>
              Sort alerts
              <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                <option value="severity">Highest risk first</option>
                <option value="updated">Most recently updated</option>
              </select>
            </label>
          </div>

          {visibleAlerts.length > 0 ? (
            <ol className="risk-alert-list" aria-label="At-risk student alerts">
              {visibleAlerts.map(({ alert, riskLevel }, index) => {
                const key =
                  alert.id ||
                  `${alert.student_id || 'student'}-${alert.course_id || alert.course_label || index}`
                return (
                  <li key={key}>
                    <AlertCard
                      alert={alert}
                      riskLevel={riskLevel}
                      onSelectAlert={onSelectAlert}
                    />
                  </li>
                )
              })}
            </ol>
          ) : (
            <p className="risk-alerts-empty" role="status">
              No alerts match this severity filter.
            </p>
          )}
        </>
      )}
    </section>
  )
}
