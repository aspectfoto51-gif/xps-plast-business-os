import { useMutation, useQueryClient } from '@tanstack/react-query'
import { notifications } from '@mantine/notifications'
import { api, ApiError } from '../api/client'
import type { Task } from '../api/types'

export interface ReschedulePreview {
  current: { planned_start: string | null; planned_end: string | null }
  proposed: { planned_start: string | null; planned_end: string | null }
  earliest_start: string | null
  conflicts: { kind: string; message: string; task: { number: number; title: string } }[]
  affected_tasks: { id: string; number: number; title: string }[]
  goal: { id: string; title: string } | null
  note: string
}

export const previewReschedule = (id: string, planned_start: string | null, planned_end: string | null) =>
  api<ReschedulePreview>(`/tasks/${id}/preview-reschedule/`, { method: 'POST', body: { planned_start, planned_end } })

export function showError(e: unknown) {
  if (e instanceof ApiError && e.status === 409) {
    notifications.show({ color: 'yellow', title: 'Запись уже изменена', message: 'Кто-то изменил её раньше вас. Данные обновлены, повторите действие.' })
  } else {
    notifications.show({ color: 'red', title: 'Не удалось сохранить', message: e instanceof Error ? e.message : 'Ошибка' })
  }
}

export function useTaskMutations() {
  const qc = useQueryClient()
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['tasks'] })
    qc.invalidateQueries({ queryKey: ['dashboard'] })
    qc.invalidateQueries({ queryKey: ['task'] })
  }
  const create = useMutation({
    mutationFn: (body: Partial<Task>) => api<Task>('/tasks/', { method: 'POST', body }),
    onSuccess: (t) => {
      invalidate()
      notifications.show({ color: 'green', message: `Задача #${t.number} создана` })
    },
  })
  const update = useMutation({
    mutationFn: ({ id, ...body }: Partial<Task> & { id: string; reason?: string }) =>
      api<Task>(`/tasks/${id}/`, { method: 'PATCH', body }),
    onSuccess: () => {
      invalidate()
      notifications.show({ color: 'green', message: 'Сохранено' })
    },
    onError: (e) => {
      invalidate()
      showError(e)
    },
  })
  const archive = useMutation({
    mutationFn: (id: string) => api(`/tasks/${id}/`, { method: 'DELETE' }),
    onSuccess: () => {
      invalidate()
      notifications.show({ message: 'Задача перенесена в архив' })
    },
  })
  return { create, update, archive }
}
