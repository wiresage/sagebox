export function Sparkline({ values, max = 100, width = 160, height = 36, label }: { values: number[]; max?: number; width?: number; height?: number; label: string }) {
  if (values.length < 2) return <svg className="sparkline" width="100%" height={height} role="img" aria-label={`${label}: collecting`} />
  const step = width / (values.length - 1)
  const top = Math.max(max, ...values, 1)
  const points = values.map((v, i) => `${(i * step).toFixed(1)},${(height - 2 - (v / top) * (height - 4)).toFixed(1)}`).join(' ')
  return (
    <svg className="sparkline" width="100%" height={height} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={`${label}: ${values[values.length - 1]}`}>
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}
