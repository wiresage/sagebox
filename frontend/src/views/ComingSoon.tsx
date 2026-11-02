export function ComingSoon({ title, children }: { title: string; children?: string }) {
  return (
    <section className="page">
      <header className="page-head">
        <h1>{title}</h1>
      </header>
      <div className="empty-state">
        <p>{children ?? 'This part of the proof of concept is not built yet.'}</p>
      </div>
    </section>
  )
}
