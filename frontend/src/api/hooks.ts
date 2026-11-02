import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { history } from '../lib/history'
import { api } from './client'
import type { MenuData, NeighborsResponse, Router, RouterInfo, RouterInput, SessionInfo, Settings, TableData, TableSpec } from './types'

export const keys = {
  session: ['session'] as const,
  routers: ['routers'] as const,
  tables: ['tables'] as const,
  connection: (id: string) => ['connection', id] as const,
  dashboard: (id: string) => ['dashboard', id] as const,
  table: (id: string, name: string) => ['table', id, name] as const,
  menu: (id: string, path: string) => ['menu', id, path] as const,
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
  return useQuery({
    queryKey: keys.connection(routerId),
    queryFn: () => api.post<{ connected: boolean; info: RouterInfo }>(`/api/routers/${routerId}/connect`),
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

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings'), staleTime: Infinity, retry: false })
}

export function useNeighbors() {
  return useQuery({ queryKey: ['neighbors'], queryFn: () => api.get<NeighborsResponse>('/api/neighbors'), refetchInterval: 3000, retry: false })
}
