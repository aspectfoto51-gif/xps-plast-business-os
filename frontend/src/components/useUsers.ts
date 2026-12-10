import { useQuery } from '@tanstack/react-query'
import { api, type Paginated } from '../api/client'
import type { Goal, UserBrief } from '../api/types'
import { useAuth } from '../auth/AuthContext'

export function useUsers() {
  return useQuery({
    queryKey: ['users'],
    queryFn: () => api<Paginated<UserBrief>>('/users/', { params: { page_size: 500 } }),
    select: (d) => d.results.map((u) => ({ value: u.id, label: u.display_name })),
    staleTime: 10 * 60_000,
  })
}

export function useGoalOptions() {
  const { can } = useAuth()
  return useQuery({
    queryKey: ['goals', 'options'],
    queryFn: () => api<Paginated<Goal>>('/goals/', { params: { page_size: 500 } }),
    select: (d) => d.results.map((g) => ({ value: g.id, label: g.title })),
    enabled: can('strategy.view'),
  })
}
