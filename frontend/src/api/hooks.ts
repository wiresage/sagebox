import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { history } from '../lib/history'
import { api } from './client'
import type {
  AuthStatus,
  Change,
  Component,
  ChangeCardData,
  ChatDetail,
  ChatSummary, ClaudeAccount,
  MenuData,
  Metrics,
  ModelList,
  NeighborsResponse,
  ProviderTest,
  PromptKind,
  PromptsResponse,
  ProvidersResponse,
  ProviderStatus,
  Router,
  RouterInfo,
  RouterInput,
  SessionInfo,
  Settings,
  TableData,
  TableSpec,
} from './types'

export const keys = {
  session: ['session'] as const,
  routers: ['routers'] as const,
  tables: ['tables'] as const,
  connection: (id: string) => ['connection', id] as const,
  dashboard: (id: string) => ['dashboard', id] as const,
  table: (id: string, name: string) => ['table', id, name] as const,
  menu: (id: string, path: string) => ['menu', id, path] as const,
}

export function useAuthStatus() {
  return useQuery({ queryKey: ['auth'], queryFn: () => api.get<AuthStatus>('/api/auth/status'), retry: 1, staleTime: Infinity })
}

/** Where a saved secret ends up, in words: a local run has the OS keychain, a server its own encrypted store. */
export function useSecretPlace(): string {
  return useSession().data?.mode === 'server' ? 'encrypted on the server' : 'in the OS keychain'
}

export function useSession() {
  return useQuery({ queryKey: keys.session, queryFn: () => api.get<SessionInfo>('/api/session'), staleTime: Infinity, retry: false })
}

export function useRouters() {
  return useQuery({ queryKey: keys.routers, queryFn: () => api.get<Router[]>('/api/routers'), retry: false })
}

export function useSaveRouter() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id?: string; input: Partial<RouterInput> }) =>
      id ? api.patch<Router>(`/api/routers/${id}`, input) : api.post<Router>('/api/routers', input),
    onSuccess: (_router, { id }) => {
      void client.invalidateQueries({ queryKey: keys.routers })
      if (id) void client.invalidateQueries({ queryKey: keys.connection(id) })
    },
  })
}

export function useDeleteRouter() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.del(`/api/routers/${id}`),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.routers }),
  })
}

/** Opens (or reuses) the session. Fails with code `host_key_unknown` until the user trusts the key. */
export function useConnection(routerId: string) {
  const client = useQueryClient()
  return useQuery({
    queryKey: keys.connection(routerId),
    queryFn: async () => {
      try {
        return await api.post<{ connected: boolean; info: RouterInfo }>(`/api/routers/${routerId}/connect`)
      } finally {
        void client.invalidateQueries({ queryKey: keys.routers }) // the list says which routers are logged in; the menus follow it
      }
    },
    retry: false,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  })
}

export function useTrust(routerId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (fingerprint: string) => api.post<Router>(`/api/routers/${routerId}/trust`, { fingerprint }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.routers })
      void client.invalidateQueries({ queryKey: keys.connection(routerId) })
    },
  })
}

export function useDashboard(routerId: string) {
  return useQuery({
    queryKey: keys.dashboard(routerId),
    queryFn: async () => {
      const data = await api.get<{ info: RouterInfo; fetched_at: number }>(`/api/routers/${routerId}/dashboard`)
      history.push(`${routerId}:cpu`, data.info.cpu_load)
      history.push(`${routerId}:memory`, data.info.memory_used_percent)
      return data
    },
    refetchInterval: 2000,
    retry: false,
  })
}

export function useMetrics(routerId: string) {
  return useQuery({
    queryKey: ['metrics', routerId],
    queryFn: async () => {
      const data = await api.get<{ metrics: Metrics; fetched_at: number }>(`/api/routers/${routerId}/metrics`)
      const sum = (key: 'rx' | 'tx') => data.metrics.interfaces.filter((i) => i.name !== 'lo').reduce((n, i) => n + i[key], 0)
      history.push(`${routerId}:total:rx`, sum('rx'))
      history.push(`${routerId}:total:tx`, sum('tx'))
      return data
    },
    refetchInterval: 3000,
    retry: false,
  })
}

export function useComponents() {
  return useQuery({ queryKey: ['components'], queryFn: () => api.get<Component[]>('/api/components'), staleTime: Infinity, retry: false })
}

export function useClaudeUpdate() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ ok: boolean; message: string; version: string | null }>('/api/agent/claude-code/update', {}),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['claude-account'] })
      void client.invalidateQueries({ queryKey: agentKeys.models('claude-code') })
    },
  })
}

export function useTableSpecs() {
  return useQuery({ queryKey: keys.tables, queryFn: () => api.get<TableSpec[]>('/api/tables'), staleTime: Infinity })
}

export function useTable(routerId: string, name: string, refetchMs = 5000) {
  return useQuery({
    queryKey: keys.table(routerId, name),
    queryFn: () => api.get<TableData>(`/api/routers/${routerId}/tables/${encodeURIComponent(name)}`),
    refetchInterval: refetchMs,
    retry: false,
  })
}

export function useMenu(routerId: string, path: string) {
  return useQuery({
    queryKey: keys.menu(routerId, path),
    queryFn: () => api.get<MenuData>(`/api/routers/${routerId}/menu?path=${encodeURIComponent(path)}`),
    retry: false,
  })
}

/** Receive and transmit rate of one interface, read every two seconds and kept as a short history for charts. */
export function useTraffic(routerId: string | undefined, interfaceName: string) {
  return useQuery({
    queryKey: ['traffic', routerId, interfaceName],
    enabled: Boolean(routerId),
    queryFn: async () => {
      const data = await api.get<{ samples: Record<string, Record<string, unknown>>; at: number }>(
        `/api/routers/${routerId}/traffic?interfaces=${encodeURIComponent(interfaceName)}`,
      )
      const sample = data.samples[interfaceName] ?? {}
      history.push(`${routerId}:${interfaceName}:rx`, Number(sample['rx-bits-per-second'] ?? 0), 90)
      history.push(`${routerId}:${interfaceName}:tx`, Number(sample['tx-bits-per-second'] ?? 0), 90)
      return data
    },
    refetchInterval: 2000,
    retry: false,
  })
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings'), staleTime: Infinity, retry: false })
}

export function useNeighbors() {
  return useQuery({ queryKey: ['neighbors'], queryFn: () => api.get<NeighborsResponse>('/api/neighbors'), refetchInterval: 3000, retry: false })
}

// assistant -------------------------------------------------------------------------------------------------------------

export const agentKeys = {
  providers: ['providers'] as const,
  models: (id: string) => ['models', id] as const,
  chats: ['chats'] as const,
  chat: (id: string) => ['chat', id] as const,
}

export function useProviders() {
  return useQuery({ queryKey: agentKeys.providers, queryFn: () => api.get<ProvidersResponse>('/api/providers'), retry: false })
}

export function useSaveProvider() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: { model?: string; base_url?: string; api_key?: string; effort?: string } }) =>
      api.put<ProviderStatus>(`/api/providers/${id}`, body),
    onSuccess: (_status, { id }) => {
      void client.invalidateQueries({ queryKey: agentKeys.providers })
      void client.invalidateQueries({ queryKey: agentKeys.models(id) })
    },
  })
}

export function useClearProviderKey() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.del(`/api/providers/${id}/key`),
    onSuccess: () => void client.invalidateQueries({ queryKey: agentKeys.providers }),
  })
}

export function useSetActiveProvider() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (provider: string) => api.put<{ active: string }>('/api/agent/provider', { provider }),
    onSuccess: () => void client.invalidateQueries({ queryKey: agentKeys.providers }),
  })
}

export function useProviderModels(id: string, enabled: boolean) {
  return useQuery({
    queryKey: agentKeys.models(id),
    queryFn: () => api.get<ModelList>(`/api/providers/${id}/models`),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
}

export function useTestProvider() {
  // What the person typed and has not saved is sent along, so a key can be tried before it is kept.
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: { api_key?: string; base_url?: string } }) => api.post<ProviderTest>(`/api/providers/${id}/test`, body),
  })
}

export function useChats() {
  return useQuery({ queryKey: agentKeys.chats, queryFn: () => api.get<ChatSummary[]>('/api/chats'), retry: false })
}

export function useChat(id: string | null) {
  return useQuery({
    queryKey: agentKeys.chat(id ?? ''),
    queryFn: () => api.get<ChatDetail>(`/api/chats/${id}`),
    enabled: id !== null,
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })
}

export function useDeleteChat() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.del(`/api/chats/${id}`),
    onSuccess: () => void client.invalidateQueries({ queryKey: agentKeys.chats }),
  })
}

// changes ---------------------------------------------------------------------------------------------------------------

export const changeKeys = {
  list: ['changes'] as const,
  one: (id: string) => ['change', id] as const,
  card: (id: string) => ['change-card', id] as const,
}

/** States in which the router may still hold uncommitted work, so the card keeps polling. */
const LIVE = ['approved', 'applying', 'applied']

export function useChanges() {
  return useQuery({ queryKey: changeKeys.list, queryFn: () => api.get<Change[]>('/api/changes'), refetchInterval: 4000, retry: false })
}

export function useChange(id: string) {
  return useQuery({
    queryKey: changeKeys.one(id),
    queryFn: () => api.get<Change>(`/api/changes/${id}`),
    refetchInterval: (query) => (LIVE.includes(query.state.data?.status ?? '') ? 1000 : false),
    retry: false,
  })
}

/** The change with the one-time nonce that approval needs. Fetched once per card; a newer card replaces the nonce. */
export function useChangeCard(id: string, enabled: boolean) {
  return useQuery({
    queryKey: changeKeys.card(id),
    queryFn: () => api.post<ChangeCardData>(`/api/changes/${id}/card`),
    enabled,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    retry: false,
  })
}

export function useChangeAction(id: string, action: 'approve' | 'reject' | 'keep' | 'revert') {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body?: { nonce: string; sha256: string; confirmation?: string }) => api.post<Change>(`/api/changes/${id}/${action}`, body),
    onSuccess: (change) => {
      client.setQueryData(changeKeys.one(id), change)
      void client.invalidateQueries({ queryKey: changeKeys.list })
    },
  })
}

export function useClaudeAccount(enabled: boolean, watching: boolean) {
  return useQuery({
    queryKey: ['claude-account'],
    queryFn: () => api.get<ClaudeAccount>('/api/agent/claude-code'),
    enabled,
    // While the browser sign-in is open, look again until it lands.
    refetchInterval: (query) => (watching && !query.state.data?.signed_in ? 3000 : false),
  })
}

export function useClaudeLogin() {
  return useMutation({ mutationFn: () => api.post<{ started: boolean }>('/api/agent/claude-code/login', {}) })
}

// the owner's prompts ---------------------------------------------------------------------------------------------------

export function usePrompts() {
  return useQuery({ queryKey: ['prompts'], queryFn: () => api.get<PromptsResponse>('/api/prompts'), retry: false })
}

export function usePromptActions() {
  const client = useQueryClient()
  const changed = () => {
    void client.invalidateQueries({ queryKey: ['prompts'] })
    void client.invalidateQueries({ queryKey: agentKeys.chats }) // older chats say their instructions are not today's
  }
  return {
    add: useMutation({ mutationFn: (body: { kind: PromptKind; title: string; body: string }) => api.post('/api/prompts', body), onSuccess: changed }),
    update: useMutation({
      mutationFn: ({ id, patch }: { id: string; patch: { title?: string; body?: string; enabled?: boolean } }) => api.patch(`/api/prompts/${id}`, patch),
      onSuccess: changed,
    }),
    reset: useMutation({ mutationFn: (id: string) => api.post(`/api/prompts/${id}/reset`), onSuccess: changed }),
    remove: useMutation({ mutationFn: (id: string) => api.del(`/api/prompts/${id}`), onSuccess: changed }),
    order: useMutation({ mutationFn: (body: { kind: PromptKind; ids: string[] }) => api.put('/api/prompts/order', body), onSuccess: changed }),
  }
}
