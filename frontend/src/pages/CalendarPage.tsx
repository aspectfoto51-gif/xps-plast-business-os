import { useMemo, useRef, useState } from 'react'
import { Card, Grid, Loader, Select, Stack, Text, Title, Group } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import FullCalendar from '@fullcalendar/react'
import dayGridPlugin from '@fullcalendar/daygrid'
import interactionPlugin from '@fullcalendar/interaction'
import ruLocale from '@fullcalendar/core/locales/ru'
import type { EventDropArg } from '@fullcalendar/core'
import type { EventResizeDoneArg } from '@fullcalendar/interaction'
import dayjs from 'dayjs'
import { api, type Paginated } from '../api/client'
import type { Task } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { RescheduleConfirm, type RescheduleRequest } from '../components/RescheduleConfirm'
import { TaskCard } from '../components/TaskCard'
import { TaskDrawer } from '../components/TaskDrawer'
import { useUsers } from '../components/useUsers'
import { TASK_STATUS } from '../lib/dictionaries'
import { toIsoDate } from '../lib/format'

const COLORS: Record<string, string> = { gray: '#868e96', blue: '#228be6', violet: '#7950f2', green: '#40c057', yellow: '#fab005', dark: '#495057' }

export function CalendarPage() {
  const { me } = useAuth()
  const users = useUsers()
  const qc = useQueryClient()
  const [assignee, setAssignee] = useState<string | null>(me?.id ?? null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [request, setRequest] = useState<RescheduleRequest | null>(null)
  const revertRef = useRef<(() => void) | null>(null)
  const mobile = typeof window !== 'undefined' && window.innerWidth < 768

  const params = { assignee: assignee || undefined, page_size: 500, 'status__in': 'todo,in_progress,review,postponed,done' }
  const { data, isLoading } = useQuery({ queryKey: ['tasks', 'calendar', params], queryFn: () => api<Paginated<Task>>('/tasks/', { params }) })
  const tasks = useMemo(() => data?.results ?? [], [data])
  const byId = useMemo(() => new Map(tasks.map((t) => [t.id, t])), [tasks])

  const events = tasks.filter((t) => t.planned_end).map((t) => ({
    id: t.id,
    title: `#${t.number} ${t.title}`,
    start: t.planned_start ?? t.planned_end!,
    end: dayjs(t.planned_end!).add(1, 'day').format('YYYY-MM-DD'),
    allDay: true,
    backgroundColor: t.is_overdue ? '#fa5252' : COLORS[TASK_STATUS[t.status].color],
    borderColor: 'transparent',
  }))
  const undated = tasks.filter((t) => !t.planned_end && t.status !== 'done')

  const onChange = (arg: EventDropArg | EventResizeDoneArg) => {
    const t = byId.get(arg.event.id)
    if (!t || !arg.event.start) return arg.revert()
    const end = arg.event.end ? dayjs(arg.event.end).subtract(1, 'day').toDate() : arg.event.start
    revertRef.current = arg.revert
    const start = toIsoDate(arg.event.start)
    const endIso = toIsoDate(end)
    setRequest({ task: t, planned_start: t.planned_start || start !== endIso ? start : null, planned_end: endIso })
  }

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Календарь</Title>
        <Select placeholder="Все исполнители" data={users.data ?? []} value={assignee} onChange={setAssignee} clearable searchable w={240} />
      </Group>
      {isLoading ? <Loader /> : (
        <Grid>
          <Grid.Col span={{ base: 12, md: 9 }}>
            <Card withBorder>
              <FullCalendar
                plugins={[dayGridPlugin, interactionPlugin]}
                locale={ruLocale}
                initialView={mobile ? 'dayGridWeek' : 'dayGridMonth'}
                headerToolbar={{ left: 'prev,next today', center: 'title', right: 'dayGridMonth,dayGridWeek,dayGridDay' }}
                events={events}
                editable
                eventDurationEditable
                eventDrop={onChange}
                eventResize={onChange}
                eventClick={(e) => setOpenId(e.event.id)}
                height="auto"
                firstDay={1}
              />
            </Card>
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 3 }}>
            <Card withBorder>
              <Text fw={700} mb="xs">Без даты · {undated.length}</Text>
              <Stack gap="xs">
                {undated.length === 0 ? <Text size="sm" c="dimmed">Все задачи с датами</Text> : undated.map((t) => <TaskCard key={t.id} task={t} onOpen={(x) => setOpenId(x.id)} compact />)}
              </Stack>
            </Card>
          </Grid.Col>
        </Grid>
      )}
      <RescheduleConfirm request={request} onDone={(saved) => {
        if (!saved) revertRef.current?.()
        revertRef.current = null
        setRequest(null)
        qc.invalidateQueries({ queryKey: ['tasks'] })
      }} />
      <TaskDrawer taskId={openId} onClose={() => setOpenId(null)} />
    </Stack>
  )
}
