# ADR 0003: Generative UI protocol

- Status: proposed for the PoC (2026-11-02), awaiting the maintainer's OK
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
