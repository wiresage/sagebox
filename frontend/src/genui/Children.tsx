import { Fragment, type ReactNode } from 'react'

type ChildRef = string | { id: string; basePath?: string }

function refs(children: unknown): { id: string; basePath?: string }[] {
  return (Array.isArray(children) ? (children as ChildRef[]) : []).map((c) => (typeof c === 'string' ? { id: c } : c))
}

type Build = (id: string, basePath?: string) => ReactNode

/** The children of a Column or Row: static ids, or the items a template produced, each drawn by the surface. */
export function Children({ list, buildChild }: { list: unknown; buildChild: Build }) {
  return (
    <>
      {refs(list).map((child) => (
        <Fragment key={child.id}>{buildChild(child.id, child.basePath)}</Fragment>
      ))}
    </>
  )
}
