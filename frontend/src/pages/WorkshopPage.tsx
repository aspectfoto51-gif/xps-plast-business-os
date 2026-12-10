import { Badge, Card, Group, Loader, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { api, type Paginated } from '../api/client'
import { type Job, JOB_STATUS, qty, StatusPill } from '../features/common'
import { JobActions } from '../features/jobs'
import { fmtDate } from '../lib/format'

/** Режим цеха для планшета: только сегодняшние задания и крупные кнопки. */
export function WorkshopPage() {
  const today = dayjs().format('YYYY-MM-DD')
  const q = useQuery({
    queryKey: ['production-jobs', 'workshop'],
    queryFn: () => api<Paginated<Job>>('/production-jobs/', {
      params: { status__in: 'accepted,planned,in_progress,paused', planned_start__lte: today, page_size: 50, materials: 1 },
    }),
    refetchInterval: 60_000,
  })
  if (!q.data) return <Loader />
  const jobs = [...q.data.results].sort((a, b) => (a.status === 'in_progress' ? -1 : 0) - (b.status === 'in_progress' ? -1 : 0))
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Цех · {dayjs().format('dddd, D MMMM')}</Title>
        <Text c="dimmed">Обновляется автоматически</Text>
      </Group>
      {jobs.length === 0 && <Card withBorder p="xl"><Text size="xl" ta="center">На сегодня заданий нет</Text></Card>}
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        {jobs.map((j) => {
          const short = j.materials?.filter((m) => Number(m.shortage) > 0) ?? []
          return (
            <Card key={j.id} withBorder padding="lg" style={{ borderLeft: `6px solid var(--mantine-color-${JOB_STATUS[j.status]}-6)` }}>
              <Group justify="space-between" mb="sm">
                <Title order={3}>Заказ {j.order_number}</Title>
                <StatusPill map={JOB_STATUS} status={j.status} label={j.status_label} />
              </Group>
              <Text size="lg">{j.customer_name}</Text>
              <Text size="lg" fw={600}>{qty(j.planned_area_m2, 'м²')} · до {fmtDate(j.planned_end)}</Text>
              <Stack gap={2} my="sm">
                {j.items.map((it, i) => (
                  <Text key={i} size="md">• {it.product_type} {it.length_mm}×{it.width_mm}×{it.thickness_mm ?? '—'} {it.color} — <b>{it.quantity} шт.</b>{it.inserts && ` (${it.inserts})`}</Text>
                ))}
              </Stack>
              {short.length > 0 && (
                <Group gap={4} mb="sm">
                  <Badge color="red" size="lg">Не хватает:</Badge>
                  {short.map((m) => <Badge key={m.material_id} color="red" variant="light" size="lg">{m.material} {qty(m.shortage, m.unit)}</Badge>)}
                </Group>
              )}
              <JobActions job={j} big />
            </Card>
          )
        })}
      </SimpleGrid>
    </Stack>
  )
}
