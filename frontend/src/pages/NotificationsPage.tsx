import { useState } from 'react'
import { Badge, Button, Card, Code, Collapse, Group, Loader, Modal, Stack, Tabs, Text, Textarea, ThemeIcon, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { IconAlertOctagon, IconAlertTriangle, IconInfoCircle, IconRefresh } from '@tabler/icons-react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type Paginated } from '../api/client'
import type { Notification } from '../api/types'
import { useCommand } from '../features/common'
import { fmtDate, fmtDateTime } from '../lib/format'

const LEVEL = {
  info: { color: 'blue', icon: IconInfoCircle, label: 'Информация' },
  warning: { color: 'yellow', icon: IconAlertTriangle, label: 'Внимание' },
  critical: { color: 'red', icon: IconAlertOctagon, label: 'Критично' },
}

const ENTITY_LINK: Record<string, string> = {
  task: '/tasks', order: '/sales', productionjob: '/production', signal: '/notifications?tab=risks', goal: '/strategy',
  purchaseorder: '/procurement', plannedpayment: '/finance?tab=calendar',
}

interface Signal {
  id: string; rule: string; level: 'info' | 'warning' | 'critical'; title: string; message: string; formula: string
  values: Record<string, unknown>; link: string; status: string; status_label: string; first_seen: string; last_seen: string
  calculated_on: string; occurrences: number; responsible_name: string | null; resolved_at: string | null
  resolved_by_name: string | null; resolution: string
}

function SignalCard({ s, onDismiss }: { s: Signal; onDismiss: (s: Signal) => void }) {
  const [open, setOpen] = useState(false)
  const L = LEVEL[s.level]
  return (
    <Card withBorder padding="sm" opacity={s.status === 'open' ? 1 : 0.6}
      style={{ borderLeft: `4px solid var(--mantine-color-${L.color}-6)` }}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Group wrap="nowrap" align="flex-start">
          <ThemeIcon color={L.color} variant="light" aria-label={L.label}><L.icon size={18} /></ThemeIcon>
          <div>
            <Text fw={600} size="sm">{s.title}</Text>
            <Text size="sm">{s.message}</Text>
            <Text size="xs" c="dimmed">{L.label} · расчёт {fmtDate(s.calculated_on)} · впервые {fmtDateTime(s.first_seen)}
              {s.responsible_name && ` · ответственный: ${s.responsible_name}`}</Text>
            {s.status !== 'open' && <Text size="xs" c="dimmed">{s.status_label}{s.resolution && `: ${s.resolution}`}{s.resolved_by_name && ` (${s.resolved_by_name})`}</Text>}
            <Collapse expanded={open}>
              {s.formula && <Text size="xs" mt={4}>Формула: <Code>{s.formula}</Code></Text>}
              {Object.keys(s.values).length > 0 && <Text size="xs">Значения: <Code>{JSON.stringify(s.values)}</Code></Text>}
            </Collapse>
          </div>
        </Group>
        <Group gap="xs" wrap="nowrap">
          {(s.formula || Object.keys(s.values).length > 0) && <Button size="xs" variant="subtle" onClick={() => setOpen(!open)}>Как посчитано</Button>}
          {s.link && <Button size="xs" variant="light" component={Link} to={s.link}>Открыть</Button>}
          {s.status === 'open' && <Button size="xs" variant="default" onClick={() => onDismiss(s)}>Закрыть вручную</Button>}
        </Group>
      </Group>
    </Card>
  )
}

function Risks() {
  const [scope, setScope] = useState('open')
  const [dismiss, setDismiss] = useState<Signal | null>(null)
  const [reason, setReason] = useState('')
  const q = useQuery({ queryKey: ['signals', scope], queryFn: () => api<Paginated<Signal>>('/signals/', { params: { status: scope === 'open' ? 'open' : undefined, page_size: 200 } }) })
  const cmd = useCommand([['signals'], ['dashboard']], 'Риск закрыт')
  const recalc = useCommand([['signals'], ['dashboard'], ['notifications']], 'Риски пересчитаны')
  return (
    <Stack>
      <Group justify="space-between">
        <Text size="sm" c="dimmed">Прочтение уведомления не закрывает риск. Риск уходит сам, когда условие устранено, или закрывается вручную с обоснованием.</Text>
        <Group gap="xs">
          <Button size="xs" variant={scope === 'open' ? 'filled' : 'default'} onClick={() => setScope('open')}>Активные</Button>
          <Button size="xs" variant={scope === 'all' ? 'filled' : 'default'} onClick={() => setScope('all')}>Все</Button>
          <Button size="xs" variant="light" leftSection={<IconRefresh size={14} />} loading={recalc.isPending} onClick={() => recalc.mutate({ path: '/signals/recalculate/' })}>Пересчитать</Button>
        </Group>
      </Group>
      {!q.data ? <Loader /> : q.data.results.length === 0 ? <Card withBorder><Text c="dimmed">Активных рисков нет.</Text></Card>
        : q.data.results.map((s) => <SignalCard key={s.id} s={s} onDismiss={setDismiss} />)}
      <Modal opened={!!dismiss} onClose={() => setDismiss(null)} title="Закрыть риск вручную">
        <Stack>
          <Text size="sm">{dismiss?.title}</Text>
          <Textarea label="Обоснование решения" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Button disabled={!reason.trim()} onClick={() => cmd.mutate({ path: `/signals/${dismiss!.id}/dismiss/`, body: { reason } }, { onSuccess: () => { setDismiss(null); setReason('') } })}>Закрыть риск</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

function Inbox() {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: ['notifications'], queryFn: () => api<Paginated<Notification>>('/notifications/') })
  const refresh = () => qc.invalidateQueries({ queryKey: ['notifications'] })
  const read = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/read/`, { method: 'POST' }), onSuccess: refresh })
  const snooze = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/snooze/`, { method: 'POST', body: { hours: 24 } }), onSuccess: refresh })
  const readAll = useMutation({ mutationFn: () => api('/notifications/read-all/', { method: 'POST' }), onSuccess: refresh })
  return (
    <Stack>
      <Group justify="end"><Button variant="light" onClick={() => readAll.mutate()}>Отметить все прочитанными</Button></Group>
      {isLoading ? <Loader /> : data?.results.length === 0 ? (
        <Card withBorder><Text c="dimmed">Уведомлений нет.</Text></Card>
      ) : data?.results.map((n) => {
        const L = LEVEL[n.level]
        const link = ENTITY_LINK[n.entity_type]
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
              <Group gap="xs" wrap="nowrap">
                {link && <Button size="xs" variant="subtle" component={Link} to={link} onClick={() => !n.read_at && read.mutate(n.id)}>Открыть</Button>}
                {!n.read_at && <>
                  <Button size="xs" variant="default" onClick={() => snooze.mutate(n.id)}>Отложить</Button>
                  <Button size="xs" variant="light" onClick={() => read.mutate(n.id)}>Прочитано</Button>
                </>}
              </Group>
            </Group>
          </Card>
        )
      })}
    </Stack>
  )
}

export function NotificationsPage() {
  const [params, setParams] = useSearchParams()
  const open = useQuery({ queryKey: ['signals', 'open'], queryFn: () => api<Paginated<Signal>>('/signals/', { params: { status: 'open', page_size: 200 } }) })
  const crit = open.data?.results.filter((s) => s.level === 'critical').length ?? 0
  return (
    <Stack>
      <Title order={2}>Уведомления и риски</Title>
      <Tabs value={params.get('tab') ?? 'inbox'} onChange={(t) => setParams({ tab: t ?? 'inbox' })}>
        <Tabs.List>
          <Tabs.Tab value="inbox">Уведомления</Tabs.Tab>
          <Tabs.Tab value="risks" rightSection={open.data?.count ? <Badge size="xs" color={crit ? 'red' : 'yellow'}>{open.data.count}</Badge> : null}>Активные риски</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="inbox" pt="md"><Inbox /></Tabs.Panel>
        <Tabs.Panel value="risks" pt="md"><Risks /></Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
