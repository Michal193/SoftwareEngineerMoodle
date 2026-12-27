// AB#256: a small confirmation window. Escape or "ביטול" closes it without doing anything.
import { useEffect, useRef } from 'react'

const overlay = { position: 'fixed', inset: 0, background: 'rgba(0, 0, 0, 0.45)', display: 'grid', placeItems: 'center', padding: 16, zIndex: 1000 }
const box = { background: '#fff', color: '#222', borderRadius: 8, padding: 20, width: '100%', maxWidth: 420, boxSizing: 'border-box' }

export default function ConfirmDialog({ title, children, busy, onConfirm, onCancel }) {
  const cancel = useRef(null)
  const confirm = useRef(null)

  // Focus moves into the window when it opens, and back to the button that opened it when it closes.
  useEffect(() => {
    const opener = document.activeElement
    cancel.current?.focus()
    return () => opener?.focus?.()
  }, [])

  function onKeyDown(event) {
    if (event.key === 'Escape' && !busy) onCancel()
    if (event.key === 'Tab') { // keep the keyboard inside the window
      event.preventDefault()
      const next = document.activeElement === cancel.current ? confirm : cancel
      next.current?.focus()
    }
  }

  return <div style={overlay}>
    <div role="dialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-text"
      dir="rtl" style={box} onKeyDown={onKeyDown}>
      <h3 id="confirm-title" style={{ marginTop: 0 }}>{title}</h3>
      <div id="confirm-text">{children}</div>
      <p style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 0 }}>
        <button type="button" ref={confirm} onClick={onConfirm} disabled={busy}>{busy ? 'שומר…' : 'אישור'}</button>
        <button type="button" ref={cancel} onClick={onCancel} disabled={busy}>ביטול</button>
      </p>
    </div>
  </div>
}
