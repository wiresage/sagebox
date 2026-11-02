import { Fragment } from 'react'

import { parseBlocks, parseInline } from '../lib/markdown'
import { useToast } from './toast-context'

function Inline({ text }: { text: string }) {
  return (
    <>
      {parseInline(text).map((part, index) => {
        switch (part.kind) {
          case 'code':
            return <code key={index}>{part.text}</code>
          case 'strong':
            return <strong key={index}>{part.text}</strong>
          case 'em':
            return <em key={index}>{part.text}</em>
          case 'link':
            return (
              <a key={index} href={part.href} rel="noopener noreferrer">
                {part.text}
              </a>
            )
          default:
            return <Fragment key={index}>{part.text}</Fragment>
        }
      })}
    </>
  )
}

function Lines({ text }: { text: string }) {
  const lines = text.split('\n')
  return (
    <>
      {lines.map((line, index) => (
        <Fragment key={index}>
          {index > 0 ? <br /> : null}
          <Inline text={line} />
        </Fragment>
      ))}
    </>
  )
}

function CodeBlock({ text, language }: { text: string; language: string }) {
  const toast = useToast()
  function copy() {
    navigator.clipboard.writeText(text).then(
      () => toast.show('Copied.', 'success'),
      () => toast.show('Copying is not available here. Select the text and press Ctrl+C.', 'error'),
    )
  }
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{language || 'text'}</span>
        <button type="button" className="link-button" onClick={copy}>
          Copy
        </button>
      </div>
      <pre>
        <code>{text}</code>
      </pre>
    </div>
  )
}

/** An answer as formatted text. Only elements built here are shown; no HTML from the text is ever interpreted. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      {parseBlocks(text).map((block, index) => {
        switch (block.kind) {
          case 'heading':
            return (
              <p key={index} className="md-heading">
                <Inline text={block.text} />
              </p>
            )
          case 'list': {
            const items = block.items.map((item, i) => (
              <li key={i}>
                <Inline text={item} />
              </li>
            ))
            return block.ordered ? <ol key={index}>{items}</ol> : <ul key={index}>{items}</ul>
          }
          case 'code':
            return <CodeBlock key={index} text={block.text} language={block.language} />
          case 'quote':
            return (
              <blockquote key={index}>
                <Lines text={block.text} />
              </blockquote>
            )
          default:
            return (
              <p key={index}>
                <Lines text={block.text} />
              </p>
            )
        }
      })}
    </div>
  )
}
