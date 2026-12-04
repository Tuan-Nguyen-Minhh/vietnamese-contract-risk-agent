/**
 * Hook dữ liệu session bằng TanStack Query (CLAUDE.md mục 9).
 * Kiểu dữ liệu từ `src/lib/events.ts`; API client `src/lib/api.ts`.
 *
 * `queryClient` là singleton dùng chung: `<QueryClientProvider client={queryClient}>`
 * (Task 6) và store lượt chạy gọi `queryClient.invalidateQueries`.
 */
import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type CreateSessionInput } from '../../lib/api'
import type { RoleCode } from '../../lib/events'

/** Query keys (Task 5): `["sessions"]`, `["session", id]`, `["article", law, article]`, `["config"]`. */
export const queryClient = new QueryClient()

export function useSessions() {
  return useQuery({
    queryKey: ['sessions'],
    queryFn: () => api.listSessions(),
  })
}

export function useSession(id: string) {
  return useQuery({
    queryKey: ['session', id],
    queryFn: () => api.getSession(id),
    enabled: id !== '',
  })
}

export function useCreateSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateSessionInput) => api.createSession(input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['sessions'] })
    },
  })
}

export type RenameSessionInput = { id: string; title: string }

export function useRenameSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, title }: RenameSessionInput) => api.renameSession(id, title),
    onSuccess: (_data, { id }) => {
      void qc.invalidateQueries({ queryKey: ['sessions'] })
      void qc.invalidateQueries({ queryKey: ['session', id] })
    },
  })
}

export function useDeleteSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.deleteSession(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: ['sessions'] })
      void qc.invalidateQueries({ queryKey: ['session', id] })
    },
  })
}

/** `date` là `signed_date`: chỉ lấy bản điều luật có hiệu lực tại ngày ký (CLAUDE.md mục 7). */
export function useArticle(law: string, article: string, date?: string) {
  return useQuery({
    queryKey: ['article', law, article, date ?? null],
    queryFn: () => api.getArticle(law, article, date),
    enabled: law !== '' && article !== '',
  })
}

export function useAppConfig() {
  return useQuery({
    queryKey: ['config'],
    queryFn: () => api.getConfig(),
  })
}

/** RoleCode re-export cho consumer hook. */
export type { RoleCode }
