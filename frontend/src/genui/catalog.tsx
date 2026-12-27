/**
 * The components a generated view may use: the catalog SageBox owns. Each entry is an A2UI component API (a Zod schema of its
 * properties) and the React implementation that draws it. The same list exists on the server (`src/sagebox/genui/catalog.py`,
 * exported to `catalog.json`); a test compares the two. No component accepts HTML, style, script or a URL, and the catalog has
 * no functions, so a view cannot navigate anywhere or run anything.
 */

import { createComponentImplementation, type ReactComponentImplementation } from '@a2ui/react/v0_9'
import { Catalog } from '@a2ui/web_core/v0_9'
import { Fragment } from 'react'

import { Markdown } from '../components/Markdown'
import { apis, CATALOG_ID } from './apis'
import { Children } from './Children'
import { LiveTable } from './LiveTable'
import { ModalView } from './ModalView'
import { TrafficChart } from './TrafficChart'

function str(value: unknown): string {
  return typeof value === 'string' ? value : value === undefined || value === null ? '' : String(value)
}

const JUSTIFY: Record<string, string> = { start: 'flex-start', center: 'center', end: 'flex-end', spaceBetween: 'space-between' }
const ALIGN: Record<string, string> = { start: 'flex-start', center: 'center', end: 'flex-end', stretch: 'stretch' }

const implementations: ReactComponentImplementation[] = [
  createComponentImplementation(apis.Text, ({ props }) => {
    const text = str(props.text)
    const variant = props.variant ?? 'body'
    if (variant === 'h2') return <h2 className="gu-text h2">{text}</h2>
    if (variant === 'h3') return <h3 className="gu-text h3">{text}</h3>
    return (
      <div className={`gu-text ${variant}`}>
        <Markdown text={text} />
      </div>
    )
  }),
  createComponentImplementation(apis.Column, ({ props, buildChild }) => (
    <div className="gu-column" style={{ alignItems: ALIGN[props.align ?? 'stretch'] }}>
      <Children list={props.children} buildChild={buildChild} />
    </div>
  )),
  createComponentImplementation(apis.Row, ({ props, buildChild }) => (
    <div className="gu-row" style={{ alignItems: ALIGN[props.align ?? 'center'], justifyContent: JUSTIFY[props.justify ?? 'start'] }}>
      <Children list={props.children} buildChild={buildChild} />
    </div>
  )),
  createComponentImplementation(apis.Card, ({ props, buildChild }) => (
    <section className="gu-card">
      {props.title ? <h3 className="gu-card-title">{str(props.title)}</h3> : null}
      {buildChild(str(props.child))}
    </section>
  )),
  createComponentImplementation(apis.Modal, ({ props, buildChild }) => (
    <ModalView label={str(props.label)} title={str(props.title) || str(props.label)} open={props.open === true}>
      {buildChild(str(props.child))}
    </ModalView>
  )),
  createComponentImplementation(apis.Divider, () => <hr className="gu-divider" />),
  createComponentImplementation(apis.Button, ({ props, buildChild }) => (
    <button type="button" className={props.variant === 'primary' ? 'primary' : undefined} onClick={() => props.action?.()}>
      {buildChild(str(props.child))}
    </button>
  )),
  createComponentImplementation(apis.TextField, ({ props }) => (
    <label className="gu-field">
      {str(props.label)}
      <input
        value={str(props.value)}
        inputMode={props.variant === 'number' ? 'numeric' : undefined}
        placeholder={props.placeholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => props.setValue?.(event.target.value)}
      />
    </label>
  )),
  createComponentImplementation(apis.SelectField, ({ props }) => (
    <label className="gu-field">
      {str(props.label)}
      <select value={str(props.value)} onChange={(event) => props.setValue?.(event.target.value)}>
        {(props.options ?? []).map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )),
  createComponentImplementation(apis.StatCard, ({ props }) => (
    <div className="gu-stat">
      <div className="muted">{str(props.label)}</div>
      <div className="gu-stat-value">{str(props.value)}</div>
      {props.hint ? <div className="muted">{str(props.hint)}</div> : null}
    </div>
  )),
  createComponentImplementation(apis.LineChart, ({ props }) => (
    <TrafficChart title={props.title} router={props.source.router} interfaceName={props.source.interface} height={props.height ?? 200} />
  )),
  createComponentImplementation(apis.DataTable, ({ props }) => (
    <LiveTable title={props.title} source={props.source} columns={props.columns} rows={props.rows} editable={props.editable === true} />
  )),
  createComponentImplementation(apis.Details, ({ props }) => (
    <section className="gu-details">
      {props.title ? <h3 className="gu-card-title">{props.title}</h3> : null}
      <dl className="facts">
        {(props.items ?? []).map((item, index) => (
          <Fragment key={index}>
            <dt>{item.label}</dt>
            <dd>{str(item.value)}</dd>
          </Fragment>
        ))}
      </dl>
    </section>
  )),
  createComponentImplementation(apis.CodeBlock, ({ props }) => (
    <pre className="commands" aria-label="Code">
      {props.code}
    </pre>
  )),
]

export const sageboxCatalog = new Catalog(CATALOG_ID, 'v0.9', implementations, [])
