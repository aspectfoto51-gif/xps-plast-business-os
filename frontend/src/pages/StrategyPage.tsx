import { useState } from 'react'
import {
  Badge, Button, Card, Drawer, Group, Loader, Modal, NumberInput, Select, SimpleGrid, Stack, Table, Tabs, Text,
  Textarea, TextInput, Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useForm } from '@mantine/form'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { IconPlus } from '@tabler/icons-react'
import { api, ApiError, type Paginated } from '../api/client'
import type { Goal, Task } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { TaskCard } from '../components/TaskCard'
import { TaskDrawer } from '../components/TaskDrawer'
import { useUsers } from '../components/useUsers'
import { GOAL_LEVEL, GOAL_STATUS, PRIORITY, toOptions } from '../lib/dictionaries'
import { fmtDate, fmtDateTime, fmtNumber, toIsoDate } from '../lib/format'
import { GoalProgress } from './HomePage'

type GoalForm = {
  title: string; description: string; owner: string; parent: string | null; level: string; status: string; priority: string
  start_date: string | null; target_date: string | null; kpi_name: string; unit: string; direction: string
  base_value: number | string; target_value: number | string; fact_source: string; reason: string
}

const emptyGoal = (ownerId: string, parent: string | null = null): GoalForm => ({
  title: '', description: '', owner: ownerId, parent, level: parent ? 'quarter' : 'year', status: 'planned', priority: 'P2',
  start_date: null, target_date: null, kpi_name: '', unit: '', direction: 'increase', base_value: '', target_value: '', fact_source: '', reason: '',
})

function GoalEditor({ goal, parent, onDone }: { goal?: Goal; parent?: string | null; onDone: () => void }) {
  const { me } = useAuth()
  const users = useUsers()
  const qc = useQueryClient()
  const form = useForm<GoalForm>({
    initialValues: goal
      ? { ...emptyGoal(goal.owner), ...goal, base_value: goal.base_value ?? '', target_value: goal.target_value ?? '', reason: '' } as GoalForm
      : emptyGoal(me!.id, parent ?? null),
    validate: { title: (v) => (v.trim() ? null : 'Введите название') },
  })
  const planChanged = goal && (
    String(form.getValues().target_value ?? '') !== String(goal.target_value ?? '') ||
    toIsoDate(form.getValues().target_date) !== goal.target_date ||
    String(form.getValues().base_value ?? '') !== String(goal.base_value ?? '')
  )
  const save = form.onSubmit(async (v) => {
    const body = {
      ...v,
      start_date: toIsoDate(v.start_date), target_date: toIsoDate(v.target_date),
      base_value: v.base_value === '' ? null : String(v.base_value),
      target_value: v.target_value === '' ? null : String(v.target_value),
      ...(goal ? { version: goal.version } : {}),
    }
    try {
      await api(goal ? `/goals/${goal.id}/` : '/goals/', { method: goal ? 'PATCH' : 'POST', body })
      qc.invalidateQueries({ queryKey: ['goals'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      notifications.show({ color: 'green', message: goal ? 'Цель сохранена' : 'Цель создана' })
      onDone()
    } catch (e) {
      if (e instanceof ApiError) {
        form.setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
        if (!Object.keys(e.fieldErrors).length) notifications.show({ color: 'red', message: e.message })
      }
    }
  })
  return (
    <form onSubmit={save}>
      <Stack>
        <TextInput label="Название цели" {...form.getInputProps('title')} />
        <SimpleGrid cols={2}>
          <Select label="Владелец результата" data={users.data ?? []} {...form.getInputProps('owner')} />
          <Select label="Уровень" data={toOptions(GOAL_LEVEL)} {...form.getInputProps('level')} />
          <Select label="Статус" data={toOptions(GOAL_STATUS)} {...form.getInputProps('status')} />
          <Select label="Приоритет" data={toOptions(PRIORITY)} {...form.getInputProps('priority')} />
          <DatePickerInput label="Начало" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('start_date')} />
          <DatePickerInput label="Целевая дата" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('target_date')} />
        </SimpleGrid>
        <Text fw={600} size="sm">Показатель (KPI)</Text>
        <SimpleGrid cols={2}>
          <TextInput label="Название показателя" placeholder="Выручка за месяц" {...form.getInputProps('kpi_name')} />
          <TextInput label="Единица" placeholder="₽, м², %" {...form.getInputProps('unit')} />
          <NumberInput label="Базовое значение" thousandSeparator=" " {...form.getInputProps('base_value')} />
          <NumberInput label="Целевое значение" thousandSeparator=" " {...form.getInputProps('target_value')} />
          <Select label="Направление" data={[{ value: 'increase', label: 'Рост' }, { value: 'decrease', label: 'Снижение' }]} {...form.getInputProps('direction')} />
          <TextInput label="Источник факта" {...form.getInputProps('fact_source')} />
        </SimpleGrid>
        <Textarea label="Описание" autosize minRows={2} {...form.getInputProps('description')} />
        {planChanged && (
          <Textarea label="Причина изменения плана" description="Будет создана новая версия цели; предыдущая останется в истории." required {...form.getInputProps('reason')} />
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>Отмена</Button>
          <Button type="submit" loading={form.submitting}>Сохранить</Button>
        </Group>
      </Stack>
    </form>
  )
}

function GoalCard({ goalId, onAddChild }: { goalId: string; onAddChild: (id: string) => void }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [openTask, setOpenTask] = useState<string | null>(null)
  const goal = useQuery({ queryKey: ['goals', goalId], queryFn: () => api<Goal>(`/goals/${goalId}/`) })
  const versions = useQuery({
    queryKey: ['goals', goalId, 'versions'],
    queryFn: () => api<{ number: number; target_value: string | null; target_date: string | null; comment: string; author_name: string; created_at: string }[]>(`/goals/${goalId}/versions/`),
  })
  const tasks = useQuery({ queryKey: ['tasks', { goal: goalId }], queryFn: () => api<Paginated<Task>>('/tasks/', { params: { goal: goalId, page_size: 200 } }) })
  const [fact, setFact] = useState<number | string>('')
  const addFact = useMutation({
    mutationFn: () => {
      const today = new Date()
      const first = new Date(today.getFullYear(), today.getMonth(), 1)
      return api('/kpi-values/', { method: 'POST', body: { goal: goalId, kind: 'fact', value: String(fact), period_start: toIsoDate(first), period_end: toIsoDate(today), source: 'Ввод вручную' } })
    },
    onSuccess: () => {
      setFact('')
      qc.invalidateQueries({ queryKey: ['goals'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      notifications.show({ color: 'green', message: 'Факт записан' })
    },
  })

  if (!goal.data) return <Loader />
  const g = goal.data
  if (editing) return <GoalEditor goal={g} onDone={() => setEditing(false)} />
  return (
    <Stack>
      <Group justify="space-between">
        <Badge color={GOAL_STATUS[g.status].color}>{GOAL_STATUS[g.status].label}</Badge>
        <Text size="sm" c="dimmed">Версия плана {g.plan_version}</Text>
      </Group>
      <GoalProgress goal={g} />
      <Group>
        <Button onClick={() => setEditing(true)}>Редактировать</Button>
        <Button variant="light" leftSection={<IconPlus size={16} />} onClick={() => onAddChild(g.id)}>Добавить этап</Button>
      </Group>
      <Tabs defaultValue="overview">
        <Tabs.List>
          <Tabs.Tab value="overview">Обзор</Tabs.Tab>
          <Tabs.Tab value="tasks">Задачи · {tasks.data?.count ?? 0}</Tabs.Tab>
          <Tabs.Tab value="history">История плана</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="overview" pt="md">
          <Stack>
            <SimpleGrid cols={2}>
              <div><Text size="xs" c="dimmed">Владелец</Text><Text size="sm">{g.owner_name}</Text></div>
              <div><Text size="xs" c="dimmed">Срок</Text><Text size="sm">{fmtDate(g.start_date)} – {fmtDate(g.target_date)}</Text></div>
              <div><Text size="xs" c="dimmed">Показатель</Text><Text size="sm">{g.kpi_name || '—'}</Text></div>
              <div><Text size="xs" c="dimmed">База → цель</Text><Text size="sm">{fmtNumber(g.base_value, g.unit)} → {fmtNumber(g.target_value, g.unit)}</Text></div>
              <div><Text size="xs" c="dimmed">Источник факта</Text><Text size="sm">{g.fact_source || '—'}</Text></div>
            </SimpleGrid>
            {g.description && <Text size="sm">{g.description}</Text>}
            <Card withBorder>
              <Text size="sm" fw={600} mb="xs">Внести факт за текущий месяц</Text>
              <Group align="flex-end">
                <NumberInput placeholder={g.unit || 'значение'} value={fact} onChange={setFact} thousandSeparator=" " />
                <Button disabled={fact === ''} loading={addFact.isPending} onClick={() => addFact.mutate()}>Записать</Button>
              </Group>
            </Card>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="tasks" pt="md">
          <Stack gap="xs">
            {tasks.data?.results.length === 0 && <Text size="sm" c="dimmed">К цели пока не привязаны задачи.</Text>}
            {tasks.data?.results.map((t) => <TaskCard key={t.id} task={t} onOpen={(x) => setOpenTask(x.id)} />)}
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="history" pt="md">
          <Table>
            <Table.Thead><Table.Tr><Table.Th>Версия</Table.Th><Table.Th>Цель</Table.Th><Table.Th>Срок</Table.Th><Table.Th>Комментарий</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {versions.data?.map((v) => (
                <Table.Tr key={v.number}>
                  <Table.Td>{v.number}</Table.Td>
                  <Table.Td>{fmtNumber(v.target_value, g.unit)}</Table.Td>
                  <Table.Td>{fmtDate(v.target_date)}</Table.Td>
                  <Table.Td><Text size="sm">{v.comment || '—'}</Text><Text size="xs" c="dimmed">{v.author_name} · {fmtDateTime(v.created_at)}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Tabs.Panel>
      </Tabs>
      <TaskDrawer taskId={openTask} onClose={() => setOpenTask(null)} />
    </Stack>
  )
}

export function StrategyPage() {
  const [openGoal, setOpenGoal] = useState<string | null>(null)
  const [creating, setCreating] = useState<{ parent: string | null } | null>(null)
  const { data, isLoading } = useQuery({ queryKey: ['goals', 'list'], queryFn: () => api<Paginated<Goal>>('/goals/', { params: { page_size: 500 } }) })
  const goals = data?.results ?? []
  const roots = goals.filter((g) => !g.parent)
  const children = (id: string) => goals.filter((g) => g.parent === id)

  const renderGoal = (g: Goal, depth = 0): React.ReactNode => (
    <div key={g.id} style={{ marginLeft: depth * 24 }}>
      <Card withBorder padding="sm" mb="xs" style={{ cursor: 'pointer' }} onClick={() => setOpenGoal(g.id)}>
        <Group justify="space-between" mb={4}>
          <Text size="xs" c="dimmed">{GOAL_LEVEL[g.level]}</Text>
          <Badge size="sm" color={GOAL_STATUS[g.status].color} variant="light">{GOAL_STATUS[g.status].label}</Badge>
        </Group>
        <GoalProgress goal={g} />
      </Card>
      {children(g.id).map((c) => renderGoal(c, depth + 1))}
    </div>
  )

  const selected = goals.find((g) => g.id === openGoal)
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Стратегия</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={() => setCreating({ parent: null })}>Новая цель</Button>
      </Group>
      {isLoading ? <Loader /> : roots.length === 0 ? (
        <Card withBorder><Text c="dimmed">Целей пока нет. Нажмите «Новая цель», чтобы задать первую годовую цель.</Text></Card>
      ) : roots.map((g) => renderGoal(g))}
      <Drawer opened={!!openGoal} onClose={() => setOpenGoal(null)} position="right" size="xl" title={selected?.title}>
        {openGoal && <GoalCard goalId={openGoal} onAddChild={(id) => setCreating({ parent: id })} />}
      </Drawer>
      <Modal opened={!!creating} onClose={() => setCreating(null)} title="Новая цель" size="lg">
        {creating && <GoalEditor parent={creating.parent} onDone={() => setCreating(null)} />}
      </Modal>
    </Stack>
  )
}
