const paths = {
  layers: 'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
  logs: 'M4 4h16v16H4z M8 8h8 M8 12h8 M8 16h4',
  sync: 'M3 11a9 9 0 0 1 16-5l2 2 M21 3v5h-5 M21 13a9 9 0 0 1-16 5l-2-2 M3 21v-5h5',
  upload: 'M12 16V3m-5 5 5-5 5 5 M4 15v5h16v-5',
  export: 'M12 3v12m-5-5 5 5 5-5 M4 16v4h16v-4',
  All: 'M15 20v-2a5 5 0 0 0-5-5H8a5 5 0 0 0-5 5v2 M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M17 4a4 4 0 0 1 0 7 M18 14q4 1 4 6',
  API: 'M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16',
  Database: 'M4 6a8 3.5 0 1 0 16 0 8 3.5 0 1 0-16 0v12a8 3.5 0 0 0 16 0V6 M4 12a8 3.5 0 0 0 16 0',
  Both: 'M15 12a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M22 12a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2',
  close: 'M6 6l12 12 M18 6 6 18',
  prev: 'M15 6l-6 6 6 6', next: 'M9 6l6 6-6 6',
  sort: 'M8 9l4-4 4 4 M8 15l4 4 4-4',
  up: 'M12 20V4m-6 6 6-6 6 6', down: 'M12 4v16m-6-6 6 6 6-6',
  refresh: 'M20 10a8 8 0 1 0 0 5 M20 4v6h-6',
}
export default function Icon({ name, size = 17, spin = false }) {
  return <svg aria-hidden="true" className={spin ? 'spin' : ''} width={size} height={size}
    viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
    strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>
}
