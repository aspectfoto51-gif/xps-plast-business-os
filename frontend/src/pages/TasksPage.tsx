import { useMemo, useState } from 'react'
import { DndContext, PointerSensor, KeyboardSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core'
import { Button, Card, Group, Loader, Modal, Paper, ScrollArea, SegmentedControl, Select, Stack, Table, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconSearch } from '@tabler/icons-react'
import { api, type Paginated } from '../api/client'
import type { Task, TaskStatus } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { TaskBadges } from '../components/Badges'
import { TaskCard } from '../components/TaskCard'
import { TaskDrawer } from '../components/TaskDrawer'
import { useTaskMutations } from '../components/taskApi'
import { useUsers } from '../components/useUsers'
import { KANBAN_COLUMNS, TASK_STATUS, toOptions } from '../lib/dictionaries'
import { fmtDate } from '../lib/format'

function DraggableCard({ task, onOpen }: { task: Task; onOpen: (t: Task) => void }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: task.id, data: task })
  const style = { transform: transform ? `translate(${transform.x}px, ${transform.y}px)` : undefined, opacity: isDragging ? 0.6 : 1, zIndex: isDragging ? 10 : undefined, position: 'relative' as const }
  return (
    <div ref={setNodeRef} style={style} {...listeners} {...attributes}>
      <TaskCard task={task} onOpen={onOpen} compact />
    </div>
  )
}

function Column({ status, tasks, onOpen }: { status: TaskStatus; tasks: Task[]; onOpen: (t: Task) => void }) {
  const { setNodeRef, isOver } = useDroppable({ id: status })
  return (
    <Paper ref={setNodeRef} withBorder p="xs" w={270} miw={270} bg={isOver ? 'blue.0' : 'gray.1'} style={{ minHeight: 400 }}>
      <Text fw={700} mb="xs" c={TASK_STATUS[status].color === 'gray' ? undefined : TASK_STATUS[status].color}>
        {TASK_STATUS[status].label} · {tasks.length}
      </Text>
      <Stack gap="xs">
        {tasks.map((t) => <DraggableCard key={t.id} task={t} onOpen={onOpen} />)}
      </Stack>
    </Paper>
  )
}

export function TasksPage() {
  const { me } = useAuth()
  const users = useUsers()
  const qc = useQueryClient()
  const { update } = useTaskMutations()
  const [view, setView] = useState('kanban')
  const [assignee, setAssignee] = useState<string | null>(me?.id ?? null)
  const [status, setStatus] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  const [pendingCancel, setPendingCancel] = useState<Task | null>(null)
  const [cancelReason, setCancelReason] = useState('')
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor))

  const params = { assignee: assignee || undefined, status: status || undefined, search: search || undefined, page_size: 500 }
  const { data, isLoading } = useQuery({
    queryKey: ['tasks', params],
    queryFn: () => api<Paginated<Task>>('/tasks/', { params }),
  })
  const tasks = useMemo(() => data?.results ?? [], [data])

  const moveTo = (task: Task, to: TaskStatus, cancel_reason?: string) => {
    // оптимистичное перемещение с откатом при ошибке
    const key = ['tasks', params]
    const prev = qc.getQueryData<Paginated<Task>>(key)
    if (prev) qc.setQueryData(key, { ...prev, results: prev.results.map((t) => (t.id === task.id ? { ...t, status: to } : t)) })
    update.mutate(
      { id: task.id, version: task.version, status: to, ...(cancel_reason ? { cancel_reason } : {}) },
      { onError: () => prev && qc.setQueryData(key, prev) },
    )
  }

  const onDragEnd = (e: DragEndEvent) => {
    const task = e.active.data.current as Task | undefined
    const to = e.over?.id as TaskStatus | undefined
    if (!task || !to || task.status === to) return
    if (to === 'cancelled') {
      setPendingCancel(task)
      return
    }
    moveTo(task, to)
  }

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Задачи</Title>
        <SegmentedControl value={view} onChange={setView} data={[{ value: 'kanban', label: 'Канбан' }, { value: 'list', label: 'Список' }]} />
      </Group>
      <Card withBorder padding="sm">
        <Group>
          <TextInput placeholder="Поиск по названию" leftSection={<IconSearch size={16} />} value={search} onChange={(e) => setSearch(e.currentTarget.value)} w={260} />
          <Select placeholder="Все исполнители" data={users.data ?? []} value={assignee} onChange={setAssignee} clearable searchable w={220} />
          {view === 'list' && <Select placeholder="Все статусы" data={toOptions(TASK_STATUS)} value={status} onChange={setStatus} clearable w={200} />}
          <Button variant="subtle" onClick={() => { setAssignee(me?.id ?? null); setStatus(null); setSearch('') }}>Только мои</Button>
          <Button variant="subtle" onClick={() => setAssignee(null)}>Все</Button>
        </Group>
      </Card>

      {isLoading ? <Loader /> : view === 'kanban' ? (
        <ScrollArea type="auto" offsetScrollbars>
          <DndContext sensors={sensors} onDragEnd={onDragEnd}>
            <Group align="flex-start" wrap="nowrap" gap="sm">
              {KANBAN_COLUMNS.map((s) => (
                <Column key={s} status={s} tasks={tasks.filter((t) => t.status === s)} onOpen={(t) => setOpenId(t.id)} />
              ))}
            </Group>
          </DndContext>
        </ScrollArea>
      ) : tasks.length === 0 ? (
        <Card withBorder><Text c="dimmed">Задач не найдено. Создайте задачу кнопкой «Создать» вверху.</Text></Card>
      ) : (
        <Card withBorder padding={0}>
          <Table.ScrollContainer minWidth={800}>
            <Table highlightOnHover verticalSpacing="sm">
              <Table.Thead>
                <Table.Tr><Table.Th>№</Table.Th><Table.Th>Задача</Table.Th><Table.Th>Исполнитель</Table.Th><Table.Th>Срок</Table.Th><Table.Th>Статус</Table.Th></Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {tasks.map((t) => (
                  <Table.Tr key={t.id} onClick={() => setOpenId(t.id)} style={{ cursor: 'pointer' }}>
                    <Table.Td>{t.number}</Table.Td>
                    <Table.Td>{t.title}</Table.Td>
                    <Table.Td>{t.assignee_name || '—'}</Table.Td>
                    <Table.Td c={t.is_overdue ? 'red' : undefined}>{fmtDate(t.planned_end)}</Table.Td>
                    <Table.Td><TaskBadges status={t.status} priority={t.priority} overdue={t.is_overdue} /></Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      )}

      <TaskDrawer taskId={openId} onClose={() => setOpenId(null)} />

      <Modal opened={!!pendingCancel} onClose={() => setPendingCancel(null)} title="Отмена задачи">
        <Stack>
          <Text size="sm">Задача #{pendingCancel?.number} «{pendingCancel?.title}» будет отменена.</Text>
          <Textarea label="Причина отмены" required value={cancelReason} onChange={(e) => setCancelReason(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPendingCancel(null)}>Не отменять</Button>
            <Button color="red" disabled={!cancelReason.trim()} onClick={() => {
              if (pendingCancel) moveTo(pendingCancel, 'cancelled', cancelReason)
              setPendingCancel(null)
              setCancelReason('')
            }}>Отменить задачу</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
