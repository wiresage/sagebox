export function Meter({ label, value, detail }: { label: string; value: number; detail?: string }) {
  const level = value >= 90 ? 'bad' : value >= 70 ? 'warn' : 'good'
  return (
    <div className="meter" role="group" aria-label={label}>
      <div className="meter-head">
        <span>{label}</span>
        <strong>{value}%</strong>
      </div>
      <div className="meter-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} aria-label={label}>
        <div className={`meter-fill ${level}`} style={{ width: `${value}%` }} />
      </div>
      {detail ? <div className="meter-detail">{detail}</div> : null}
    </div>
  )
}
