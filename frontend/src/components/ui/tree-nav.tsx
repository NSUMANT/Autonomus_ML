import { animate, motion, useMotionValue, useReducedMotion } from 'motion/react'
import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import './tree-nav.css'

export type TreeNavItem = {
  id: string
  label: string
}

type RowGeometry = {
  id: string
  top: number
  height: number
}

type TreeNavProps = {
  items: readonly TreeNavItem[]
  activeId: string
  onSelect: (id: string) => void
  label?: string
  className?: string
}

export function TreeNav({ items, activeId, onSelect, label = 'Workspace navigation', className = '' }: TreeNavProps) {
  const navRef = useRef<HTMLElement>(null)
  const [rows, setRows] = useState<RowGeometry[]>([])
  const prefersReducedMotion = useReducedMotion()
  const backgroundY = useMotionValue(0)
  const backgroundHeight = useMotionValue(44)
  const backgroundColor = useMotionValue('#303030')
  const markerY = useMotionValue(0)
  const accentY = useMotionValue(0)
  const accentHeight = useMotionValue(44)
  const backgroundOpacity = useMotionValue(0)
  const markerOpacity = useMotionValue(0)
  const backgroundAnimation = useRef<ReturnType<typeof animate> | null>(null)
  const backgroundHeightAnimation = useRef<ReturnType<typeof animate> | null>(null)
  const backgroundColorAnimation = useRef<ReturnType<typeof animate> | null>(null)
  const markerAnimation = useRef<ReturnType<typeof animate> | null>(null)
  const accentAnimation = useRef<ReturnType<typeof animate> | null>(null)
  const accentHeightAnimation = useRef<ReturnType<typeof animate> | null>(null)

  const measureRows = useCallback(() => {
    const nav = navRef.current
    if (!nav) return
    const navTop = nav.getBoundingClientRect().top
    const measured = Array.from(nav.querySelectorAll<HTMLButtonElement>('[data-tree-nav-item]')).map((button) => ({
      id: button.dataset.treeNavItem ?? '',
      top: button.getBoundingClientRect().top - navTop,
      height: button.getBoundingClientRect().height,
    }))
    setRows((previous) => {
      if (previous.length === measured.length && previous.every((row, index) =>
        row.id === measured[index].id && Math.abs(row.top - measured[index].top) < .5 && Math.abs(row.height - measured[index].height) < .5)) return previous
      return measured
    })
  }, [])

  const moveTo = useCallback((id: string | null) => {
    const row = id ? rows.find((candidate) => candidate.id === id) : undefined
    if (!row) {
      backgroundOpacity.jump(0)
      markerOpacity.jump(0)
      return
    }

    const markerOffset = row.top + (row.height - 7) / 2
    for (const animation of [backgroundAnimation, backgroundHeightAnimation, backgroundColorAnimation, markerAnimation, accentAnimation, accentHeightAnimation]) animation.current?.stop()
    if (prefersReducedMotion) {
      backgroundY.jump(row.top)
      backgroundHeight.jump(row.height)
      backgroundColor.jump(id === activeId ? '#303030' : '#242424')
      markerY.jump(markerOffset)
      accentY.jump(row.top)
      accentHeight.jump(row.height)
      backgroundOpacity.jump(1)
      markerOpacity.jump(1)
      return
    }

    backgroundAnimation.current = animate(backgroundY, row.top, { type: 'spring', stiffness: 640, damping: 56, visualDuration: .2 })
    backgroundHeightAnimation.current = animate(backgroundHeight, row.height, { type: 'spring', stiffness: 640, damping: 56, visualDuration: .2 })
    backgroundColorAnimation.current = animate(backgroundColor, id === activeId ? '#303030' : '#242424', { duration: .18, ease: 'easeOut' })
    markerAnimation.current = animate(markerY, markerOffset, { type: 'spring', stiffness: 640, damping: 56, visualDuration: .2 })
    accentAnimation.current = animate(accentY, row.top, { type: 'spring', stiffness: 640, damping: 56, visualDuration: .2 })
    accentHeightAnimation.current = animate(accentHeight, row.height, { type: 'spring', stiffness: 640, damping: 56, visualDuration: .2 })
    backgroundOpacity.set(1)
    markerOpacity.set(1)
  }, [accentHeight, accentY, activeId, backgroundColor, backgroundHeight, backgroundOpacity, backgroundY, markerOpacity, markerY, prefersReducedMotion, rows])

  useLayoutEffect(() => {
    const nav = navRef.current
    if (!nav) return
    measureRows()
    const observer = new ResizeObserver(measureRows)
    observer.observe(nav)
    nav.querySelectorAll('[data-tree-nav-item]').forEach((row) => observer.observe(row))
    window.addEventListener('resize', measureRows)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', measureRows)
      backgroundAnimation.current?.stop()
      backgroundHeightAnimation.current?.stop()
      backgroundColorAnimation.current?.stop()
      markerAnimation.current?.stop()
      accentAnimation.current?.stop()
      accentHeightAnimation.current?.stop()
    }
  }, [items, measureRows])

  useLayoutEffect(() => {
    moveTo(activeId)
  }, [activeId, moveTo, rows])

  if (!items.length) return null

  return (
    <nav ref={navRef} className={`tree-nav ${className}`.trim()} aria-label={label} onPointerLeave={() => moveTo(activeId)} onBlurCapture={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) moveTo(activeId) }}>
      <div className="tree-nav-rail" aria-hidden="true" />
      <div className="tree-nav-terminal" aria-hidden="true" />
      <motion.div className="tree-nav-background" style={{ y: backgroundY, height: backgroundHeight, backgroundColor, opacity: backgroundOpacity }} aria-hidden="true" />
      <motion.div className="tree-nav-accent" style={{ y: accentY, height: accentHeight, opacity: markerOpacity }} aria-hidden="true" />
      <motion.div className="tree-nav-marker" style={{ y: markerY, opacity: markerOpacity }} aria-hidden="true" />
      <ul className="tree-nav-list">
        {items.map((item) => {
          const selected = activeId === item.id
          return (
            <li key={item.id} className="tree-nav-entry">
              <button
                type="button"
                data-tree-nav-item={item.id}
                className={`tree-nav-button${selected ? ' is-active' : ''}`}
                aria-current={selected ? 'page' : undefined}
                onPointerEnter={(event) => { if (event.pointerType !== 'touch') moveTo(item.id) }}
                onFocus={() => moveTo(item.id)}
                onClick={() => onSelect(item.id)}
              >
                <span>{item.label}</span>
              </button>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
