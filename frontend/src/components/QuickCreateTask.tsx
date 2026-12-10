import { useState } from 'react'
import { Button, Collapse, Group, Modal, Select, Stack, Textarea, TextInput } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useForm } from '@mantine/form'
import { ApiError } from '../api/client'
import type { Priority, TaskType } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { PRIORITY, TASK_TYPE, toOptions } from '../lib/dictionaries'
import { toIsoDate } from '../lib/format'
import { useTaskMutations } from './taskApi'
import { useGoalOptions, useUsers } from './useUsers'

/** Быстрое создание: обязательны только название; исполнитель по умолчанию — вы. */
export function QuickCreateTask({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { me, can } = useAuth()
  const users = useUsers()
  const goals = useGoalOptions()
  const { create } = useTaskMutations()
  const [more, setMore] = useState(false)
  const form = useForm({
    initialValues: {
      title: '',
      assignee: me?.id ?? '',
      planned_end: null as string | null,
      planned_start: null as string | null,
      priority: 'P3' as Priority,
      type: 'department' as TaskType,
      goal: null as string | null,
      description: '',
    },
    validate: { title: (v) => (v.trim() ? null : 'Введите название') },
  })

  const close = () => {
    form.reset()
    setMore(false)
    onClose()
  }

  const submit = form.onSubmit(async (v) => {
    try {
      await create.mutateAsync({
        ...v,
        planned_end: toIsoDate(v.planned_end),
        planned_start: toIsoDate(v.planned_start),
        goal: v.goal || null,
      })
      close()
    } catch (e) {
      if (e instanceof ApiError) form.setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
    }
  })

  const typeOptions = toOptions(TASK_TYPE).filter((o) => o.value !== 'strategic' || can('strategy.view'))

  return (
    <Modal opened={opened} onClose={close} title="Новая задача" size="lg">
      <form onSubmit={submit}>
        <Stack>
          <TextInput label="Что нужно сделать" placeholder="Например: заказать клей" data-autofocus size="md" {...form.getInputProps('title')} />
          <Group grow>
            <Select label="Исполнитель" data={users.data ?? []} searchable {...form.getInputProps('assignee')} />
            <DatePickerInput label="Срок" placeholder="Без срока" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('planned_end')} />
          </Group>
          <Button variant="subtle" onClick={() => setMore((m) => !m)} w="fit-content" px={0}>
            {more ? 'Скрыть дополнительные поля' : 'Ещё поля: приоритет, тип, цель, описание'}
          </Button>
          <Collapse expanded={more}>
            <Stack>
              <Group grow>
                <Select label="Приоритет" data={toOptions(PRIORITY)} {...form.getInputProps('priority')} />
                <Select label="Тип" data={typeOptions} {...form.getInputProps('type')} />
                <DatePickerInput label="Начало" clearable valueFormat="DD.MM.YYYY" {...form.getInputProps('planned_start')} />
              </Group>
              {can('strategy.view') && (
                <Select label="Цель" data={goals.data ?? []} clearable searchable {...form.getInputProps('goal')} />
              )}
              <Textarea label="Описание" autosize minRows={2} {...form.getInputProps('description')} />
            </Stack>
          </Collapse>
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>Отмена</Button>
            <Button type="submit" loading={create.isPending}>Создать</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
