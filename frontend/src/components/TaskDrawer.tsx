import { useEffect, useState } from 'react'
import {
  Alert, Button, Checkbox, Divider, Drawer, Group, List, Loader, Modal, Select, SimpleGrid, Stack, Text,
  Textarea, TextInput, Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useForm } from '@mantine/form'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { IconAlertTriangle, IconArchive, IconPencil } from '@tabler/icons-react'
import { api, ApiError } from '../api/client'
import type { Task } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PRIORITY, TASK_STATUS, TASK_TYPE, toOptions } from '../lib/dictionaries'
import { fmtDate, fmtDateTime, toIsoDate } from '../lib/format'
import { TaskBadges } from './Badges'
import { previewReschedule, type ReschedulePreview, useTaskMutations } from './taskApi'
import { useGoalOptions, useUsers } from './useUsers'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed">{label}</Text>
      <Text size="sm">{children}</Text>
    </div>
  )
}

type FormValues = {
  title: string
  description: string
  assignee: string | null
  priority: string
  status: string
  type: string
  goal: string | null
  planned_start: string | null
  planned_end: string | null
  cancel_reason: string
}

function toForm(t: Task): FormValues {
  return {
    title: t.title, description: t.description, assignee: t.assignee, priority: t.priority, status: t.status,
    type: t.type, goal: t.goal, planned_start: t.planned_start, planned_end: t.planned_end, cancel_reason: t.cancel_reason,
  }
}

/** Боковая панель задачи: просмотр, затем «Редактировать» → сохранить/отменить. */
export function TaskDrawer({ taskId, onClose }: { taskId: string | null; onClose: () => void }) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const users = useUsers()
  const goals = useGoalOptions()
  const { update, archive } = useTaskMutations()
  const [editing, setEditing] = useState(false)
  const [preview, setPreview] = useState<ReschedulePreview | null>(null)
  const [reason, setReason] = useState('')
  const [confirmClose, setConfirmClose] = useState(false)
  const [comment, setComment] = useState('')

  const { data: task, isLoading } = useQuery({
    queryKey: ['task', taskId],
    queryFn: () => api<Task>(`/tasks/${taskId}/`),
    enabled: !!taskId,
  })
  const comments = useQuery({
    queryKey: ['task', taskId, 'comments'],
    queryFn: () => api<{ id: string; author_name: string; text: string; created_at: string }[]>(`/tasks/${taskId}/comments/`),
    enabled: !!taskId,
  })
  const addComment = useMutation({
    mutationFn: (text: string) => api(`/tasks/${taskId}/comments/`, { method: 'POST', body: { text } }),
    onSuccess: () => {
      setComment('')
      qc.invalidateQueries({ queryKey: ['task', taskId, 'comments'] })
    },
  })

  const form = useForm<FormValues>({
    initialValues: toForm({} as Task),
    validate: {
      title: (v) => (v?.trim() ? null : 'Введите название'),
      cancel_reason: (v, values) => (values.status === 'cancelled' && !v?.trim() ? 'Укажите причину отмены' : null),
      planned_end: (v, values) => (v && values.planned_start && v < values.planned_start ? 'Срок раньше начала' : null),
    },
  })

  useEffect(() => {
    if (task && !editing) {
      form.setValues(toForm(task))
      form.resetDirty(toForm(task))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task, editing])

  useEffect(() => setEditing(false), [taskId])

  const requestClose = () => {
    if (editing && form.isDirty()) setConfirmClose(true)
    else onClose()
  }

  const doSave = async (withReason = '') => {
    if (!task) return
    const v = form.getValues()
    try {
      await update.mutateAsync({
        id: task.id,
        version: task.version,
        ...v,
        goal: v.goal || null,
        planned_start: toIsoDate(v.planned_start),
        planned_end: toIsoDate(v.planned_end),
        reason: withReason,
      } as Partial<Task> & { id: string })
      setPreview(null)
      setReason('')
      setEditing(false)
    } catch (e) {
      if (e instanceof ApiError) form.setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
    }
  }

  const save = form.onSubmit(async (v) => {
    if (!task) return
    const start = toIsoDate(v.planned_start)
    const end = toIsoDate(v.planned_end)
    if (start !== task.planned_start || end !== task.planned_end) {
      setPreview(await previewReschedule(task.id, start, end))
      return
    }
    await doSave()
  })

  const canEditTask = !!task

  return (
    <>
      <Drawer opened={!!taskId} onClose={requestClose} position="right" size="lg" title={task ? `Задача #${task.number}` : 'Задача'}>
        {isLoading || !task ? (
          <Loader />
        ) : editing ? (
          <form onSubmit={save}>
            <Stack>
              <TextInput label="Название" {...form.getInputProps('title')} />
              <SimpleGrid cols={2}>
                <Select label="Статус" data={toOptions(TASK_STATUS)} {...form.getInputProps('status')} />
                <Select label="Приоритет" data={toOptions(PRIORITY)} {...form.getInputProps('priority')} />
                <Select label="Исполнитель" data={users.data ?? []} searchable {...form.getInputProps('assignee')} />
                <Select label="Тип" data={toOptions(TASK_TYPE).filter((o) => o.value !== 'strategic' || can('strategy.view'))} {...form.getInputProps('type')} />
                <DatePickerInput label="Начало" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('planned_start')} />
                <DatePickerInput label="Срок" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('planned_end')} />
              </SimpleGrid>
              {can('strategy.view') && <Select label="Цель" data={goals.data ?? []} clearable searchable {...form.getInputProps('goal')} />}
              {form.getValues().status === 'cancelled' && (
                <Textarea label="Причина отмены" required {...form.getInputProps('cancel_reason')} />
              )}
              <Textarea label="Описание" autosize minRows={3} {...form.getInputProps('description')} />
              <Group justify="flex-end">
                <Button variant="default" onClick={() => { form.reset(); setEditing(false) }}>Отмена</Button>
                <Button type="submit" loading={update.isPending}>Сохранить</Button>
              </Group>
            </Stack>
          </form>
        ) : (
          <Stack>
            <Title order={4}>{task.title}</Title>
            <TaskBadges status={task.status} priority={task.priority} overdue={task.is_overdue} />
            <SimpleGrid cols={2}>
              <Field label="Исполнитель">{task.assignee_name || 'не назначен'}</Field>
              <Field label="Инициатор">{task.initiator_name}</Field>
              <Field label="Начало">{fmtDate(task.planned_start)}</Field>
              <Field label="Срок">{fmtDate(task.planned_end)}</Field>
              <Field label="Тип">{TASK_TYPE[task.type]}</Field>
              <Field label="Цель">{task.goal_title || '—'}</Field>
              <Field label="Факт начала">{fmtDateTime(task.actual_start)}</Field>
              <Field label="Факт окончания">{fmtDateTime(task.actual_end)}</Field>
            </SimpleGrid>
            {task.description && <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{task.description}</Text>}
            {task.status === 'cancelled' && <Alert color="gray" title="Причина отмены">{task.cancel_reason}</Alert>}
            {task.checklist.length > 0 && (
              <Stack gap={4}>
                <Text size="sm" fw={600}>Чек-лист</Text>
                {task.checklist.map((c, i) => <Checkbox key={i} label={c.text} checked={c.done} readOnly />)}
              </Stack>
            )}
            <Group>
              {canEditTask && <Button leftSection={<IconPencil size={16} />} onClick={() => setEditing(true)}>Редактировать</Button>}
              {task.status !== 'done' && (
                <Button variant="light" color="green" loading={update.isPending}
                  onClick={() => update.mutate({ id: task.id, version: task.version, status: 'done' })}>
                  Отметить выполненной
                </Button>
              )}
              <Button variant="subtle" color="gray" leftSection={<IconArchive size={16} />}
                onClick={() => archive.mutate(task.id, { onSuccess: onClose })}>
                В архив
              </Button>
            </Group>
            <Divider label="Комментарии" />
            {comments.data?.length === 0 && <Text size="sm" c="dimmed">Комментариев пока нет</Text>}
            {comments.data?.map((c) => (
              <div key={c.id}>
                <Text size="xs" c="dimmed">{c.author_name} · {fmtDateTime(c.created_at)}</Text>
                <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{c.text}</Text>
              </div>
            ))}
            <Group align="flex-end">
              <Textarea style={{ flex: 1 }} placeholder="Написать комментарий" autosize value={comment} onChange={(e) => setComment(e.currentTarget.value)} />
              <Button disabled={!comment.trim()} loading={addComment.isPending} onClick={() => addComment.mutate(comment)}>Отправить</Button>
            </Group>
          </Stack>
        )}
      </Drawer>

      <Modal opened={!!preview} onClose={() => setPreview(null)} title="Проверка переноса сроков" size="lg">
        {preview && (
          <Stack>
            <SimpleGrid cols={2}>
              <Field label="Сейчас">{fmtDate(preview.current.planned_start)} – {fmtDate(preview.current.planned_end)}</Field>
              <Field label="Станет">{fmtDate(preview.proposed.planned_start)} – {fmtDate(preview.proposed.planned_end)}</Field>
            </SimpleGrid>
            {preview.goal && <Field label="Связанная цель">{preview.goal.title}</Field>}
            {preview.earliest_start && <Field label="Ближайшая возможная дата начала">{fmtDate(preview.earliest_start)}</Field>}
            {preview.conflicts.length > 0 ? (
              <Alert color="yellow" icon={<IconAlertTriangle />} title={`Конфликты: ${preview.conflicts.length}`}>
                <List size="sm">{preview.conflicts.map((c, i) => <List.Item key={i}>{c.message}</List.Item>)}</List>
              </Alert>
            ) : (
              <Alert color="green">Конфликтов с зависимыми задачами нет.</Alert>
            )}
            <Text size="sm" c="dimmed">{preview.note}</Text>
            <Textarea label="Причина переноса" placeholder="Например: задержка поставки станка" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setPreview(null)}>Вернуться</Button>
              <Button loading={update.isPending} onClick={() => doSave(reason)}>Подтвердить перенос этой задачи</Button>
            </Group>
          </Stack>
        )}
      </Modal>

      <Modal opened={confirmClose} onClose={() => setConfirmClose(false)} title="Несохранённые изменения">
        <Text size="sm">Изменения не сохранены. Закрыть без сохранения?</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setConfirmClose(false)}>Остаться</Button>
          <Button color="red" onClick={() => { setConfirmClose(false); setEditing(false); onClose() }}>Закрыть</Button>
        </Group>
      </Modal>
    </>
  )
}
