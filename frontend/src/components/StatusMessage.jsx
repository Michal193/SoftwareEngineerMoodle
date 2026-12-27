export default function StatusMessage({ tone = 'info', children, onRetry, id }) {
  return <div className={`status-panel status-panel--${tone}`}>
    <p id={id} role={tone === 'error' ? 'alert' : tone === 'empty' ? undefined : 'status'}>{children}</p>
    {onRetry && <button type="button" onClick={onRetry}>ניסיון חוזר</button>}
  </div>
}
