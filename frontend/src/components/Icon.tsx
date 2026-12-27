const PATHS = {
  send: 'M12 19V5 M6 11l6-6 6 6',
  dashboard: 'M3 3h8v8H3z M13 3h8v5h-8z M13 10h8v11h-8z M3 13h8v8H3z',
  router: 'M3 14h18v6H3z M7 17h.01 M11 17h.01 M7 14l-2-6 M17 14l2-6 M12 14V6',
  table: 'M3 5h18v14H3z M3 10h18 M9 5v14',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  network: 'M12 3v6 M12 15v6 M3 12h6 M15 12h6 M12 9a3 3 0 100 6 3 3 0 000-6z',
  clock: 'M12 21a9 9 0 100-18 9 9 0 000 18z M12 7v5l3 2',
  terminal: 'M4 5h16v14H4z M7 9l3 3-3 3 M12 15h5',
  search: 'M11 19a8 8 0 100-16 8 8 0 000 16z M21 21l-4.3-4.3',
  settings: 'M12 15a3 3 0 100-6 3 3 0 000 6z M4 12h2 M18 12h2 M12 4v2 M12 18v2 M6.3 6.3l1.4 1.4 M16.3 16.3l1.4 1.4 M6.3 17.7l1.4-1.4 M16.3 7.7l1.4-1.4',
  plus: 'M12 5v14 M5 12h14',
  trash: 'M3 6h18 M8 6V4h8v2 M6 6l1 14h10l1-14',
  edit: 'M12 20h9 M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z',
  play: 'M6 4l14 8-14 8z',
  alert: 'M12 3l10 18H2z M12 10v5 M12 18h.01',
  check: 'M5 13l4 4L19 7',
  x: 'M6 6l12 12 M18 6L6 18',
  chat: 'M4 5h16v11H9l-5 4z',
  history: 'M3 12a9 9 0 109-9 9 9 0 00-6.7 3 M3 4v5h5 M12 8v5l3 2',
  refresh: 'M20 11a8 8 0 10-2.3 5.7 M20 4v7h-7',
  list: 'M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01',
  copy: 'M9 9h11v11H9z M5 15V4h11',
  rewind: 'M9 14L4 9l5-5 M4 9h10a6 6 0 010 12h-3',
  signout: 'M10 4H5v16h5 M16 8l4 4-4 4 M20 12H9',
  radar: 'M12 12m-9 0a9 9 0 1018 0 9 9 0 10-18 0 M12 12l6-4 M12 12m-4 0a4 4 0 108 0 4 4 0 10-8 0',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  )
}
