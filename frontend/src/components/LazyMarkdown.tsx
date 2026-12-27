import { lazy, Suspense } from 'react'

// The Markdown parser is large and only an answer needs it: the welcome screen loads without it.
const Rendered = lazy(() => import('./Markdown').then((module) => ({ default: module.Markdown })))

/** An answer as formatted text; the words are there as they are while the renderer loads. */
export function LazyMarkdown({ text }: { text: string }) {
  return (
    <Suspense
      fallback={
        <div className="markdown">
          <p>{text}</p>
        </div>
      }
    >
      <Rendered text={text} />
    </Suspense>
  )
}
