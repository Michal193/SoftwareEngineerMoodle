import { useEffect, useRef } from 'react'

export default function PageDock({ pages, activePage, onNavigate, label = 'ניווט ראשי' }) {
  const dock = useRef(null)
  const current = useRef(null)

  useEffect(() => {
    const nav = dock.current
    const button = current.current
    if (!nav || !button || nav.scrollWidth <= nav.clientWidth) return
    const item = button.getBoundingClientRect()
    const visible = nav.getBoundingClientRect()
    const inset = 12
    if (item.left < visible.left + inset) {
      nav.scrollBy({ left: item.left - visible.left - inset })
    } else if (item.right > visible.right - inset) {
      nav.scrollBy({ left: item.right - visible.right + inset })
    }
  }, [activePage])

  return <nav ref={dock} className="page-dock" aria-label={label}>
    {pages.map(([id, title]) => <button key={id} type="button" className="page-dock__item"
      ref={id === activePage ? current : undefined}
      aria-current={id === activePage ? 'page' : undefined}
      onClick={() => onNavigate(id)}>
      <span className="page-dock__preview" data-page={id} aria-hidden="true"><span /></span>
      <span className="page-dock__label">{title}</span>
    </button>)}
  </nav>
}
