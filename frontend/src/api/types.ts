export type Router = {
  id: string
  title: string
  host: string
  port: number
  username: string
  tags: string[]
  region: string | null
  notes: string
  host_key_fingerprint: string | null
  has_password: boolean
  connected?: boolean
  created_at: string
  updated_at: string
}

export type RouterInput = {
  title: string
  host: string
  port: number
  username: string
  password?: string
  tags: string[]
  region: string | null
  notes: string
}

export type RouterInfo = {
  identity: string
  version: string
  board_name: string
  architecture: string
  uptime: string
  cpu_load: number
  cpu_count: number
  total_memory: number
  free_memory: number
  memory_used_percent: number
  total_disk: number
  free_disk: number
}

export type SessionInfo = {
  version: string
  demo: boolean
  keychain: boolean
  mode: 'local' | 'server'
  platform: string
}

export type AuthStatus = { mode: 'local' | 'server'; authenticated: boolean }

export type ColumnKind = 'text' | 'mono' | 'number' | 'bytes' | 'flag' | 'status' | 'list' | 'time'

export type Column = { key: string; title: string; kind: ColumnKind }

export type TableSpec = {
  name: string
  title: string
  group: string
  menu: string
  description: string
  columns: Column[]
  limit: number
  tail: boolean
  /** What a person may add, change or remove in this table; null when it is read only. */
  edit: TableEdit | null
}

export type EditField = { name: string; label: string; kind: string; options: string[]; required: boolean }

export type TableEdit = { fields: EditField[]; can_add: boolean; can_remove: boolean; can_toggle: boolean }

export type Row = Record<string, unknown>

export type TableData = {
  spec: TableSpec
  total: number
  truncated: boolean
  rows: Row[]
  fetched_at: number
}

export type MenuData = {
  path: string
  total: number
  truncated: boolean
  columns: string[]
  rows: Row[]
}

export type Settings = { theme: 'system' | 'light' | 'dark'; safe_mode_seconds: number; strict_script_check: boolean }

export type Neighbor = {
  mac: string
  identity: string
  version: string
  platform: string
  board: string
  address: string
  interface: string
  uptime_seconds: number | null
}

export type NeighborsResponse = { listening: boolean; error: string | null; neighbors: Neighbor[] }

export type Hit = {
  kind: 'view' | 'menu' | 'command' | 'parameter' | 'row'
  title: string
  subtitle: string
  target: { type: string; name?: string; path?: string }
}

export type ProviderStatus = {
  id: string
  label: string
  auth: 'api_key' | 'github_token' | 'none'
  default_model: string
  needs_base_url: boolean
  default_base_url: string
  help_url: string
  key_label: string
  note: string
  /** False when this kind of installation cannot offer the provider; `problem` then says why. */
  available: boolean
  /** Only a model is missing: the model menu works although the provider is not ready. */
  needs_model?: boolean
  model: string
  /** "" is the model's own default; otherwise low, medium, high, xhigh or max. */
  effort: string
  base_url: string
  has_key: boolean
  ready: boolean
  problem: string | null
}

export type ProvidersResponse = { active: string; providers: ProviderStatus[] }

export type ModelDetail = { id: string; name: string; description: string; efforts: string[]; recommended: boolean; more: boolean }

export type ModelList = { models: string[]; live: boolean; message: string | null; details?: ModelDetail[] | null }

export type ClaudeAccount = { installed: boolean; signed_in: boolean; plan: string | null; message: string; version?: string | null }

export type Component = { name: string; version: string | null; detail: string; url: string }

export type Metrics = {
  cpu_frequency: number | null
  bad_blocks: string | null
  written_sectors: number | null
  cpus: { name: string; load: number; irq: number; disk: number }[]
  health: { name: string; value: string; unit: string }[]
  connections: number | null
  max_connections: number | null
  interfaces: { name: string; rx: number; tx: number; errors: number; drops: number }[]
}

export type ProviderTest = { ok: boolean; message: string; models: string[] }

export type ChatSummary = {
  id: string
  title: string
  provider: string
  model: string
  created_at: string
  updated_at: string
  /** The chat goes on with the prompts it started with, and they are not today's. */
  instructions_changed?: boolean
}

export type StoredMessage = {
  id: number
  role: string
  content: string
  tool_name: string | null
  payload: Record<string, unknown> | null
  created_at: string
}

export type ChatDetail = ChatSummary & { messages: StoredMessage[] }

export type ScriptFinding = { rule: string; message: string; severity: string; line: number; column: number }

export type ChangeFindings = {
  script: ScriptFinding[]
  router: { ok: boolean; available: boolean; message: string; problems: { message: string; line: number | null; column: number | null }[] } | null
  refused: { line: number; command: string; reason: string }[]
  unresolved: number[]
}

export type ChangeStatus = 'invalid' | 'pending' | 'rejected' | 'approved' | 'applying' | 'applied' | 'committed' | 'rolled_back' | 'failed'

export type ChangeEvent = { at: string; kind: string; detail: string }

export type Change = {
  id: string
  router_id: string
  router_title: string
  session_id: string | null
  title: string
  summary: string
  commands: string
  commands_sha256: string
  findings: ChangeFindings
  needs_confirmation: boolean
  source: string
  status: ChangeStatus
  safe_mode: boolean
  output: string
  created_at: string
  updated_at: string
  events: ChangeEvent[]
  seconds_left: number | null
}

export type ChangeCardData = Change & { nonce: string | null }

export type PromptKind = 'system' | 'pre'

export type Prompt = { id: string; kind: PromptKind; title: string; body: string; enabled: boolean; default: boolean; edited: boolean }

export type PromptsResponse = { locked: { title: string; body: string }[]; prompts: Prompt[] }
