import { Button, Card, Group, Loader, Stack, Text, Title, ThemeIcon } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { IconAlertOctagon, IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import { api, type Paginated } from '../api/client'
import type { Notification } from '../api/types'
import { fmtDateTime } from '../lib/format'

const LEVEL = {
  info: { color: 'blue', icon: IconInfoCircle, label: 'Информация' },
  warning: { color: 'yellow', icon: IconAlertTriangle, label: 'Внимание' },
  critical: { color: 'red', icon: IconAlertOctagon, label: 'Критично' },
}

export function NotificationsPage() {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: ['notifications'], queryFn: () => api<Paginated<Notification>>('/notifications/') })
  const refresh = () => qc.invalidateQueries({ queryKey: ['notifications'] })
  const read = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/read/`, { method: 'POST' }), onSuccess: refresh })
  const snooze = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/snooze/`, { method: 'POST', body: { hours: 24 } }), onSuccess: refresh })
  const readAll = useMutation({ mutationFn: () => api('/notifications/read-all/', { method: 'POST' }), onSuccess: refresh })

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Уведомления</Title>
        <Button variant="light" onClick={() => readAll.mutate()}>Отметить все прочитанными</Button>
      </Group>
      {isLoading ? <Loader /> : data?.results.length === 0 ? (
        <Card withBorder><Text c="dimmed">Уведомлений нет.</Text></Card>
      ) : data?.results.map((n) => {
        const L = LEVEL[n.level]
        return (
          <Card key={n.id} withBorder padding="sm" opacity={n.read_at ? 0.6 : 1}>
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Group wrap="nowrap" align="flex-start">
                <ThemeIcon color={L.color} variant="light" aria-label={L.label}><L.icon size={18} /></ThemeIcon>
                <div>
                  <Text fw={600} size="sm">{n.title}</Text>
                  <Text size="sm">{n.body}</Text>
                  <Text size="xs" c="dimmed">{L.label} · {fmtDateTime(n.created_at)}</Text>
                </div>
              </Group>
              {!n.read_at && (
                <Group gap="xs" wrap="nowrap">
                  <Button size="xs" variant="default" onClick={() => snooze.mutate(n.id)}>Отложить</Button>
                  <Button size="xs" variant="light" onClick={() => read.mutate(n.id)}>Прочитано</Button>
                </Group>
              )}
            </Group>
          </Card>
        )
      })}
    </Stack>
  )
}
