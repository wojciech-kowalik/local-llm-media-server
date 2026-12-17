import { useLayoutEffect, useRef, type ReactNode } from "react"

interface Props {
  header: ReactNode
  summary?: ReactNode      // the cards that stay visible
  actions?: ReactNode      // the VRAM bar, pinned between the cards and the menu
  menu: ReactNode         // the main tab bar that stays visible
  children: ReactNode     // scrolling content
}

/** Page layout: header, summary cards, VRAM bar and main menu are pinned together; only the content scrolls. */
export function AppShell({ header, summary, actions, menu, children }: Props) {
  // md and up the pinned block's height is exposed as --pinned-h so sticky sub-tab bars can sit right below it.
  const root = useRef<HTMLDivElement>(null)
  const pinned = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = pinned.current, host = root.current
    if (!el || !host || typeof ResizeObserver === "undefined") return
    const set = () => host.style.setProperty("--pinned-h", `${el.offsetHeight}px`)
    set()
    const ro = new ResizeObserver(set)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  // md and up: header, cards, VRAM bar and menu are one pinned block.
  // On phones the order is header, menu, then the cards (Status tab) or the content.
  // Below md that block would fill the screen, so it is dissolved (`contents`): header, cards and VRAM bar scroll away
  // and only the Status / History / Logs menu stays pinned, so every tab is always one tap away.
  return (
    <div ref={root} className="min-h-screen bg-muted/30 max-md:flex max-md:flex-col max-md:pt-[env(safe-area-inset-top)]">
      <div ref={pinned} className="bg-background/95 backdrop-blur max-md:contents md:sticky md:top-0 md:z-30 md:border-b">
        <div className="mx-auto max-w-[1800px] md:px-6 max-md:contents">
          <div className="px-3 max-md:order-1 md:px-0">{header}</div>
          {summary && <div className="px-3 max-md:order-3 md:px-0">{summary}</div>}
          {actions && <div className="px-3 pt-2 max-md:order-4 md:px-0">{actions}</div>}
          <div className="px-3 pt-2 max-md:order-2 max-md:sticky max-md:top-0 max-md:z-30 max-md:mt-2 max-md:border-b max-md:bg-background/95 max-md:backdrop-blur md:px-0">{menu}</div>
        </div>
      </div>
      <main className="mx-auto grid max-md:order-5 max-md:w-full max-w-[1800px] gap-4 px-3 pt-4 pb-10 md:px-6">{children}</main>
    </div>
  )
}
