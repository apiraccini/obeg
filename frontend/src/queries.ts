import { QueryClient, queryOptions } from '@tanstack/react-query'
import {
  type CostFilter,
  getConfig,
  getCosts,
  getSession,
  listBrands,
  listSessions,
} from './api'
import { config } from './config'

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

export function sessionsQuery(brandId: string) {
  return queryOptions({
    queryKey: ['sessions', brandId],
    queryFn: () => listSessions(brandId),
  })
}

export function sessionQuery(sessionId: string) {
  return queryOptions({
    queryKey: ['session', sessionId],
    queryFn: () => getSession(sessionId),
  })
}
