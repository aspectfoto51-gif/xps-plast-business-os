import { useMemo, useState } from 'react'
import { Card, Group, Loader, SegmentedControl, Select, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Gantt, Willow, type IApi } from '@svar-ui/react-gantt'
import { Locale } from '@svar-ui/react-core'
import { ru } from '@svar-ui/core-locales'
import '@svar-ui/react-gantt/style.css'
import dayjs from 'dayjs'
import { api, ApiError } from '../api/client'
import type { Task } from '../api/types'
import { RescheduleConfirm, type RescheduleRequest } from '../components/RescheduleConfirm'
import { TaskDrawer } from '../components/TaskDrawer'
import { useUsers } from '../components/useUsers'
import { toIsoDate } from '../lib/format'

const ganttRu = {
  gantt: {
    'Task name': 'Задача', 'Start date': 'Начало', 'End date': 'Срок', Duration: 'Дн.', Task: 'Задача', Milestone: 'Веха',
    'Add task': 'Добавить', Save: 'Сохранить', Delete: 'Удалить', Links: 'Связи', Lag: 'Лаг',
  },
}

const SCALES: Record<string, { unit: string; step: number; format: string }[]> = {
  day: [{ unit: 'month', step: 1, format: '%F %Y' }, { unit: 'day', step: 1, format: '%j' }],
  week: [{ unit: 'month', step: 1, format: '%F %Y' }, { unit: 'week', step: 1, format: '%W нед.' }],
  month: [{ unit: 'year', step: 1, format: '%Y' }, { unit: 'month', step: 1, format: '%M' }],
  quarter: [{ unit: 'year', step: 1, format: '%Y' }, { unit: 'quarter', step: 1, format: 'Q%Q' }],
}
const CELL: Record<string, number> = { day: 36, week: 80, month: 90, quarter: 120 }

const columns = [
  { id: 'text', header: 'Задача', flexgrow: 1 },
  { id: 'startLabel', header: 'Начало', align: 'center' as const, width: 70 },
  { id: 'endLabel', header: 'Срок', align: 'center' as const, width: 70 },
]

export function GanttPage() {
  const qc = useQueryClient()
  const users = useUsers()
  const [scale, setScale] = useState('day')
  const [assignee, setAssignee] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [request, setRequest] = useState<RescheduleRequest | null>(null)
  const [generation, setGeneration] = useState(0)

  const params = { assignee: assignee || undefined }
  const { data, isLoading } = useQuery({
    queryKey: ['tasks', 'gantt', params],
    queryFn: () => api<{ tasks: Task[]; links: { id: string; predecessor: string; successor: string; lag_days: number }[] }>('/tasks/gantt/', { params }),
  })

  const byId = useMemo(() => new Map((data?.tasks ?? []).map((t) => [t.id, t])), [data])
  const ganttTasks = useMemo(() => (data?.tasks ?? []).filter((t) => t.status !== 'cancelled').map((t) => {
    const end = dayjs(t.planned_end!)
    const start = t.planned_start ? dayjs(t.planned_start) : end
    return {
      id: t.id,
      text: `#${t.number} ${t.title}`,
      start: start.toDate(),
      end: end.add(1, 'day').toDate(), // конец дня включительно
      progress: t.status === 'done' ? 100 : t.status === 'review' ? 80 : t.status === 'in_progress' ? 40 : 0,
      type: 'task',
      startLabel: start.format('DD.MM'),
      endLabel: end.format('DD.MM'),
      ...(t.actual_start ? { base_start: dayjs(t.actual_start).startOf('day').toDate(), base_end: dayjs(t.actual_end ?? undefined).add(1, 'day').startOf('day').toDate() } : {}),
    }
  }), [data])
  const links = useMemo(() => (data?.links ?? []).map((l) => ({ id: l.id, source: l.predecessor, target: l.successor, type: 'e2s' as const, lag: l.lag_days })), [data])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['tasks'] })
    setGeneration((g) => g + 1)
  }

  const init = (gapi: IApi) => {
    gapi.intercept('show-editor', (ev) => {
      if (ev.id) setOpenId(String(ev.id))
      return false
    })
    gapi.intercept('update-task', (ev) => {
      if (ev.inProgress) return true
      const t = byId.get(String(ev.id))
      if (!t || !ev.task.start || !ev.task.end) return false
      // Система ничего не переносит молча: сначала показываем последствия
      setRequest({ task: t, planned_start: toIsoDate(ev.task.start), planned_end: toIsoDate(dayjs(ev.task.end).subtract(1, 'day').toDate()) })
      return false
    })
    gapi.intercept('add-link', (ev) => {
      api('/task-dependencies/', { method: 'POST', body: { predecessor: String(ev.link.source), successor: String(ev.link.target) } })
        .then(() => notifications.show({ color: 'green', message: 'Связь добавлена' }))
        .catch((e) => notifications.show({ color: 'red', message: e instanceof ApiError ? e.message : 'Ошибка' }))
        .finally(refresh)
      return false
    })
    gapi.intercept('add-task', () => false)
    gapi.intercept('delete-task', () => false)
    gapi.intercept('delete-link', () => false)
    gapi.intercept('move-task', () => false)
    gapi.intercept('copy-task', () => false)
  }

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Гант</Title>
        <SegmentedControl value={scale} onChange={setScale} data={[{ value: 'day', label: 'День' }, { value: 'week', label: 'Неделя' }, { value: 'month', label: 'Месяц' }, { value: 'quarter', label: 'Квартал' }]} />
      </Group>
      <Card withBorder padding="sm">
        <Group>
          <Select placeholder="Все исполнители" data={users.data ?? []} value={assignee} onChange={setAssignee} clearable searchable w={240} />
          <Text size="sm" c="dimmed">Перетащите полосу, чтобы перенести срок; программа покажет последствия перед сохранением. Тонкая полоса под задачей — факт.</Text>
        </Group>
      </Card>
      {isLoading ? <Loader /> : ganttTasks.length === 0 ? (
        <Card withBorder><Text c="dimmed">Нет задач со сроком. Задайте срок задаче, и она появится на диаграмме.</Text></Card>
      ) : (
        <Card withBorder padding={0} style={{ height: 'calc(100vh - 260px)', minHeight: 420 }}>
          <Locale words={{ ...ru, ...ganttRu }}>
            <Willow fonts={false}>
              <Gantt
                key={`${generation}-${scale}`}
                init={init}
                tasks={ganttTasks}
                links={links}
                scales={SCALES[scale]}
                cellWidth={CELL[scale]}
                columns={columns}
                baselines
                gridWidth={360}
                markers={[{ start: new Date(), text: 'Сегодня' }]}
              />
            </Willow>
          </Locale>
        </Card>
      )}
      <RescheduleConfirm request={request} onDone={() => { setRequest(null); refresh() }} />
      <TaskDrawer taskId={openId} onClose={() => setOpenId(null)} />
    </Stack>
  )
}
