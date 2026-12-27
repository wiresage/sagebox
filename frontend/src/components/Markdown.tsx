import { Component, isValidElement, memo, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { externalLink } from '../lib/links'
import { useToast } from './toast-context'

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

/** Only web links become links. Any other scheme (javascript, data, file) leaves its words as plain text. */
const webOnly = (url: string): string => (/^https?:\/\//i.test(url) ? url : '')

const heading: Components['h1'] = ({ children }) => <p className="md-heading">{children}</p>

const components: Components = {
  a: ({ href, children }) =>
    href ? (
      <a href={href} {...externalLink()}>
        {children}
      </a>
    ) : (
      <>{children}</>
    ),
  // An answer must not make the page fetch anything: an image is only its description.
  img: ({ alt }) => <>{alt}</>,
  table: ({ children }) => (
    <div className="md-table">
      <table>{children}</table>
    </div>
  ),
  pre: ({ children }) => {
    const code = isValidElement<{ className?: string; children?: ReactNode }>(children) ? children.props : {}
    const text = String(code.children ?? '').replace(/\n$/, '')
    return <CodeBlock text={text} language={/language-([\w+-]+)/.exec(code.className ?? '')?.[1] ?? ''} />
  },
  h1: heading,
  h2: heading,
  h3: heading,
  h4: heading,
  h5: heading,
  h6: heading,
}

const plugins = [remarkGfm]

/** Text a parser cannot take (quotes nested thousands deep) is shown as it is instead of taking the chat down. */
class AsWritten extends Component<{ text: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? <pre className="md-raw">{this.props.text}</pre> : this.props.children
  }
}

/**
 * An answer as formatted text (CommonMark with GitHub's tables, strikethrough, task lists and bare links). The parser builds React
 * elements and raw HTML stays off, so nothing a model writes can become markup, a script or a fetched resource.
 */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <AsWritten text={text} key={text.length}>
        <ReactMarkdown remarkPlugins={plugins} components={components} urlTransform={webOnly}>
          {text}
        </ReactMarkdown>
      </AsWritten>
    </div>
  )
})
