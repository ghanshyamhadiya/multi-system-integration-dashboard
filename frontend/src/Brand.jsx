export function Brand() {
  return <span className="brand"><img src="/hub.svg" width="36" height="36" alt="" />Integration Hub</span>
}

// Elliptical cross-sections follow a twisted loop around the center.
export function Orbit() {
  return <svg viewBox="-310 -310 620 620" className="orbit" aria-hidden="true">
    <defs>
      <linearGradient id="ember" x1="0%" y1="0%" x2="85%" y2="95%">
        <stop stopColor="#ffb487" /><stop offset=".45" stopColor="#ff6927" />
        <stop offset="1" stopColor="#eb3c00" />
      </linearGradient>
    </defs>
    <g stroke="url(#ember)" fill="none" strokeWidth="1.65">
      {Array.from({ length: 104 }, (_, i) => {
        const t = i * Math.PI / 52
        const r = 156 + 23 * Math.cos(3 * t)
        return <ellipse key={i} rx={106} ry={46 + 21 * Math.cos(3 * t)}
          transform={`rotate(${i * 360 / 104}) translate(${r} 0) rotate(${i * 540 / 104 + 25})`} />
      })}
    </g>
  </svg>
}
