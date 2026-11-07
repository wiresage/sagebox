# ADR 0003: Generative UI protocol

- Status: accepted and built for the PoC (proposed 2026-11-02, approved with the plan; see "As built" at the end for what changed)
- Related: [ADR 0001](0001-ui-stack.md), [ADR 0002](0002-agent-runtime.md)

## Context

The agent has to build views from a prompt ("chart traffic per interface", "form to add a VLAN"). SageBox must never run model-generated code, so the model has to describe a view as data that a renderer SageBox owns turns into components.

State of the candidates on 2026-11-02:

- **A2UI** (`a2ui-project/a2ui`, Apache-2.0): a declarative JSON format. Spec v0.9.1 is the current production release, v1.0 is a release candidate (it adds `actionResponse`), v0.8 is legacy. The project calls itself an early-stage public preview. Renderers: `@a2ui/react` 0.15.0, `@a2ui/lit` 0.15.0, `@a2ui/angular` 0.14.0 on npm, the framework-neutral `@a2ui/web_core` 0.15.0, Flutter and SwiftUI not published. Python: `a2ui-core` 0.5.0 (protocol, data model, validation) and `a2ui-agent-sdk` 0.10.0 (prompt snippet for the catalog, response parsing, `RendererState.validate_payload`). The npm and PyPI packages above were published or updated on 2026-11-02, the day this record was written.
- **AG-UI** (`ag-ui-protocol/ag-ui`, MIT): an event protocol between an agent backend and a front end. Version 1.0 (`ag-ui-protocol` 1.0.0 for Python, `@ag-ui/core` and `@ag-ui/client` 1.0.3). It is not a UI format. It carries A2UI, MCP-UI or Open-JSON-UI payloads, for example as `a2ui-surface` activity events. Its A2UI integration is built around CopilotKit and a JavaScript middleware.
- **MCP-UI**, **Open-JSON-UI**, Vercel `json-render`: other generative UI formats. MCP-UI is iframe-based.

## Decision

1. **A2UI v0.9.1 is the UI protocol**, pinned exactly (Python and npm). A move to v1.0 is a later, deliberate change.
2. **SageBox owns the catalog.** One JSON Schema file (`src/sagebox/genui/catalog.json`), with a subset of the A2UI basic catalog (`Text`, `Row`, `Column`, `Card`, `Tabs`, `Divider`, `Button`, `TextField`, `ChoicePicker`, `CheckBox`) plus SageBox components (`DataTable`, `LineChart`, `BarChart`, `StatCard`, `CodeBlock`, `RouterField`). Tables and charts take a named read-only data `source` served by the backend, so the agent never handles samples. The React implementations (Zod schemas, `@a2ui/react` custom components) are checked against the JSON Schema by a test.
3. **No component can carry HTML, script, style or a URL.** Markdown is rendered with raw HTML off. The local function `openUrl` is not in the catalog.
4. **Transport:** SageBox's own WebSocket. Events use AG-UI names and the models from `ag-ui-protocol`, and A2UI surfaces travel as `ACTIVITY_SNAPSHOT` and `ACTIVITY_DELTA` events with `activityType` `a2ui-surface`, the name AG-UI's A2UI integration uses. No CopilotKit, and no `@ag-ui/client` in the PoC (the event handling is about a hundred lines and can switch to it later).
5. **How the model produces UI:** a `render_ui` tool that takes A2UI messages. The backend validates them against the catalog with `a2ui-core` and `a2ui-agent-sdk`. A validation error is returned as the tool result so the model corrects itself. The system prompt gets the catalog and a few examples from the agent SDK's prompt generator.
6. **User actions** go back as A2UI `action` events and are looked up in a registry of typed server-side actions. Each action validates its inputs and renders its RouterOS command from a template, so a form never carries a script written by the model. Free-form scripts use `propose_change` and the same approval ([architecture, section 9](../architecture.md#9-change-workflow)).
7. **The approval card is a host component** drawn by the SageBox shell, outside the catalog. A generated view cannot imitate it.

## Alternatives considered

| Option | Why not |
|---|---|
| AG-UI end to end with CopilotKit | A large React runtime and a JavaScript middleware for an agent that is written in Python. SageBox needs only the event shapes |
| MCP-UI | Iframes that render remote or model-written HTML, which breaks "never execute model-generated code" |
| Open-JSON-UI or `json-render` | No A2UI renderer ecosystem, smaller community, and `json-render` uses its own schema |
| The model writes React or HTML | Executes model-generated code. Rejected by the brief |
| A2UI over the A2A protocol | SageBox has one agent and one client in one process. A2A adds nothing here |
| Flutter GenUI | Not on the path of a Python core with a web shell |

## Consequences

- Churn: A2UI is 0.x. Exact pins, isolated modules (`src/sagebox/genui/`, `frontend/src/genui/`) and a contract test keep upgrades local.
- SageBox maintains its own components and catalog, which is what the A2UI documentation recommends for a production app.
- The set of things a generated view can do is exactly the catalog and the action registry. Adding a capability means adding a component or an action, reviewed like any code.
- Moving to AG-UI proper or to A2A later does not change the UI format.

## Revisit when

A2UI reaches 1.0 and `@a2ui/react` stabilizes, or a second client (a web or mobile front end) needs the AG-UI event stream.

## As built (2026-11-03)

Added on 2026-11-07, see the end of this section: `Modal` and editable tables.

The decision stands: A2UI v0.9.1 messages, a catalog SageBox owns, `@a2ui/react` 0.15.0 and `@a2ui/web_core` 0.15.0 as the renderer, typed server actions, a host-drawn approval card. What the build settled differently from the text above:

- **Catalog.** Twelve components: `Text`, `Column`, `Row`, `Card`, `Divider`, `Button`, `TextField`, `SelectField`, `StatCard`, `LineChart`, `DataTable`, `CodeBlock`. `SelectField` replaces `ChoicePicker` (a single value is what a form needs, and the A2UI picker holds a list); `Tabs`, `CheckBox`, `BarChart` and `RouterField` were not needed for the demos. The catalog has no functions. `catalog.json` is generated from the Pydantic models (`scripts/gen_catalog.py`) and a front end test compares it with the Zod definitions, property by property.
- **The server checks with its own models.** Each component is a strict Pydantic model; the A2UI SDK models (`a2ui-core`) build and validate the message envelopes (`createSurface`, `updateComponents`, `updateDataModel`). The SDK's catalog and message processor were not used on the server: its catalog format is a JSON document with references, and the strict models are shorter and give the model readable errors. The catalog text the model reads is written by hand next to the models. `a2ui-agent-sdk` is installed (pinned, as decided) but unused for now.
- **`render_ui` takes components, not messages.** The model gives a title, the flat component list and an optional data model. The server wraps them in the three messages. Fewer ways to get the envelope wrong, and the surface id is the server's.
- **Transport.** The view travels as a `CUSTOM` AG-UI event named `sagebox.ui` carrying the messages, not as `ACTIVITY_SNAPSHOT`. The chat stores it, so an old chat redraws its views. A view's live parts (the chart, the table) read the router through the normal API; nothing is embedded.
- **The renderer checks again.** The A2UI processor refuses a property the catalog does not declare, but it accepts an unknown component, a child that does not exist and a function call it has no function for. `frontend/src/genui/check.ts` refuses a whole view in any of those cases before it is drawn.
- **Cost.** The renderer and the catalog are about 340 kB (91 kB gzipped) and load only when a view appears.
- **Checked:** a traffic view and a VLAN form, both through the chat in the browser pane against the demo routers (the demo assistant plays the model); a form button creates a change that waits for approval on the same card as every other change. Not checked: a real model writing a view.

- **Modal and editable tables (2026-11-07).** The catalog has a `Modal` (a button that opens its child in a dialog, or opens it at once with `open`, but only for a view made in this window, not when a chat is read back) and `DataTable.editable`. An editable live table shows Edit, Enable or Disable and Remove on each row and an Add button, for the tables that have an edit spec in `src/sagebox/routeros/edits.py` (interfaces, ip-addresses, routes, firewall-filter, firewall-nat, dhcp-leases). The form fields come from that spec through `/api/tables`. The table's own buttons call one typed action, `routeros.edit_row` (table, operation, row id, values), which validates every value, quotes it and renders a fixed command. A view's own `Button` cannot name it. The result is a change request on an approval card, like every other action. The renderer needs the action context (`frontend/src/genui/actions-context.ts`) so that a part deep in a view can propose a change and a modal can close when it did.
