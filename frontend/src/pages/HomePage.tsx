import { useState } from 'react'
import { Alert, Card, Group, Loader, Progress, SimpleGrid, Stack, Text, Title, Tooltip } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconInfoCircle } from '@tabler/icons-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Dashboard, Goal, Task } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { TaskCard } from '../components/TaskCard'
import { TaskDrawer } from '../components/TaskDrawer'
import { fmtDate, fmtDateTime, fmtNumber } from '../lib/format'

export function GoalProgress({ goal }: { goal: Goal }) {
  const p = goal.progress
  const label =
    p.status === 'ok' ? `${fmtNumber(p.percent)}%`
    : p.status === 'no_data' ? 'нет данных'
    : p.status === 'achieved' ? 'достигнута' : 'не достигнута'
  return (
    <div>
      <Group justify="space-between" gap="xs">
        <Text size="sm" fw={500} lineClamp={1}>{goal.title}</Text>
        <Tooltip label={`${p.formula}. Факт: ${fmtNumber(p.fact, goal.unit)} на ${fmtDate(p.fact_date)}`} multiline w={280}>
          <Group gap={4}><Text size="sm" fw={700}>{label}</Text><IconInfoCircle size={14} /></Group>
        </Tooltip>
      </Group>
      <Progress value={p.bar ? Number(p.bar) : 0} color={p.status === 'no_data' ? 'gray' : 'blue'} mt={4} aria-label={label} />
      <Text size="xs" c="dimmed" mt={2}>
        {fmtNumber(p.fact, goal.unit)} из {fmtNumber(goal.target_value, goal.unit)} · срок {fmtDate(goal.target_date)} · {goal.owner_name}
      </Text>
    </div>
  )
}

function TaskList({ title, tasks, color, empty, onOpen }: { title: string; tasks: Task[]; color?: string; empty: string; onOpen: (t: Task) => void }) {
  return (
    <Stack gap="xs">
      <Text fw={700} c={color}>{title} · {tasks.length}</Text>
      {tasks.length === 0 ? <Text size="sm" c="dimmed">{empty}</Text> : tasks.map((t) => <TaskCard key={t.id} task={t} onOpen={onOpen} />)}
    </Stack>
  )
}

export function HomePage() {
  const { me, can } = useAuth()
  const [openId, setOpenId] = useState<string | null>(null)
  const { data, isLoading } = useQuery({ queryKey: ['dashboard'], queryFn: () => api<Dashboard>('/dashboard/'), refetchInterval: 120_000 })

  if (isLoading || !data) return <Loader />
  const open = (t: Task) => setOpenId(t.id)

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Добрый день, {me?.display_name}</Title>
        <Text size="xs" c="dimmed">Данные на {fmtDateTime(data.calculated_at)}</Text>
      </Group>

      {data.tiles.length > 0 && (
        <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }}>
          {data.tiles.map((tile) => (
            <Card key={tile.key} withBorder padding="sm" component={Link} to={tile.link}
              style={{ borderLeft: tile.level === 'critical' ? '4px solid var(--mantine-color-red-6)' : tile.level === 'warning' ? '4px solid var(--mantine-color-yellow-5)' : undefined }}>
              <Text size="xs" c="dimmed">{tile.title}</Text>
              <Text fw={700} size="xl" c={tile.level === 'critical' ? 'red' : undefined}>{tile.value ?? 'нет данных'}</Text>
              {tile.hint && <Text size="xs" c="dimmed" lineClamp={2}>{tile.hint}</Text>}
            </Card>
          ))}
        </SimpleGrid>
      )}

      <SimpleGrid cols={{ base: 1, md: can('strategy.view') ? 2 : 1 }}>
        <Card withBorder>
          <Group justify="space-between" mb="sm">
            <Title order={4}>Мои задачи</Title>
            <Text size="sm" c="dimmed">выполнено сегодня: {data.my_tasks.done_today}</Text>
          </Group>
          <Stack>
            {data.my_tasks.overdue.length > 0 && (
              <TaskList title="Просрочено" color="red" tasks={data.my_tasks.overdue} empty="" onOpen={open} />
            )}
            <TaskList title="На сегодня" tasks={data.my_tasks.today} empty="На сегодня задач нет" onOpen={open} />
            <TaskList title="Ближайшие 7 дней" tasks={data.my_tasks.upcoming} empty="Ближайших задач нет" onOpen={open} />
          </Stack>
        </Card>

        {data.goals && (
          <Stack>
            <Card withBorder>
              <Group justify="space-between" mb="sm">
                <Title order={4}>Прогресс целей</Title>
                <Text component={Link} to="/strategy" size="sm" c="blue">Все цели</Text>
              </Group>
              <Stack>
                {data.goals.length === 0 ? (
                  <Text size="sm" c="dimmed">Целей пока нет. Создайте первую в разделе «Стратегия».</Text>
                ) : (
                  data.goals.map((g) => <GoalProgress key={g.id} goal={g} />)
                )}
              </Stack>
            </Card>
            {data.partner_tasks?.map((p) => (
              <Card withBorder key={p.user.id}>
                <Text fw={700}>Задачи партнёра: {p.user.name}</Text>
                <Group mt="xs">
                  <Text size="sm">Открыто: <b>{p.open}</b></Text>
                  <Text size="sm" c={p.overdue ? 'red' : undefined}>Просрочено: <b>{p.overdue}</b></Text>
                </Group>
              </Card>
            ))}
          </Stack>
        )}
      </SimpleGrid>
      {!can('strategy.view') && (
        <Alert variant="light" color="blue">Здесь собраны ваши задачи. Новую задачу можно создать кнопкой «Создать» вверху.</Alert>
      )}
      <TaskDrawer taskId={openId} onClose={() => setOpenId(null)} />
    </Stack>
  )
}
