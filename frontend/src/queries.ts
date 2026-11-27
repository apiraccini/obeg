import { QueryClient, queryOptions } from '@tanstack/react-query'
import {
  type CostFilter,
  getConfig,
  getCosts,
  getMemory,
  getSession,
  getSetupChat,
  listBrands,
  listSessions,
  listUsers,
} from './api'
import { config } from './config'
import { getUserId } from './user'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: config.queryStaleMs, retry: 1 },
  },
})

export const configQuery = queryOptions({
  queryKey: ['config'],
  queryFn: getConfig,
  staleTime: Number.POSITIVE_INFINITY,
})

export const brandsQuery = queryOptions({
  queryKey: ['brands'],
  queryFn: listBrands,
})

export function costsQuery(filter: CostFilter) {
  return queryOptions({
    queryKey: ['costs', filter],
    queryFn: () => getCosts(filter),
  })
}

export function memoryQuery(brandId: string) {
  return queryOptions({
    queryKey: ['memory', brandId],
    queryFn: () => getMemory(brandId),
  })
}

export const usersQuery = queryOptions({
  queryKey: ['users'],
  queryFn: listUsers,
})

/** The current User's Sessions; `['sessions', brandId]` matches every User's. */
export function sessionsQuery(brandId: string) {
  return queryOptions({
    queryKey: ['sessions', brandId, getUserId()],
    queryFn: () => listSessions(brandId),
  })
}

export function sessionQuery(sessionId: string) {
  return queryOptions({
    queryKey: ['session', sessionId],
    queryFn: () => getSession(sessionId),
  })
}

export function setupChatQuery(brandId: string) {
  return queryOptions({
    queryKey: ['setup', brandId],
    queryFn: () => getSetupChat(brandId),
  })
}
