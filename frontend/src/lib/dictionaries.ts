import type { Priority, TaskStatus, TaskType } from '../api/types'

/** Цвета статусов по ТЗ: серый — запланировано, синий — в работе, зелёный — завершено, жёлтый — риск, красный — просрочка. */
export const TASK_STATUS: Record<TaskStatus, { label: string; color: string }> = {
  todo: { label: 'К выполнению', color: 'gray' },
  in_progress: { label: 'В работе', color: 'blue' },
  review: { label: 'На проверке', color: 'violet' },
  done: { label: 'Готово', color: 'green' },
  postponed: { label: 'Отложено', color: 'yellow' },
  cancelled: { label: 'Отменено', color: 'dark' },
}
export const KANBAN_COLUMNS: TaskStatus[] = ['todo', 'in_progress', 'review', 'done', 'postponed', 'cancelled']

export const PRIORITY: Record<Priority, { label: string; color: string }> = {
  P1: { label: 'P1 · критичный', color: 'red' },
  P2: { label: 'P2 · высокий', color: 'orange' },
  P3: { label: 'P3 · обычный', color: 'blue' },
  P4: { label: 'P4 · низкий', color: 'gray' },
}

export const TASK_TYPE: Record<TaskType, string> = {
  strategic: 'Стратегическая',
  personal: 'Личная',
  department: 'Отдела',
  cross: 'Межотдельская',
}

export const GOAL_STATUS: Record<string, { label: string; color: string }> = {
  planned: { label: 'Запланирована', color: 'gray' },
  in_progress: { label: 'В работе', color: 'blue' },
  done: { label: 'Достигнута', color: 'green' },
  on_hold: { label: 'Отложена', color: 'yellow' },
  cancelled: { label: 'Отменена', color: 'dark' },
}

export const GOAL_LEVEL: Record<string, string> = { year: 'Годовая цель', quarter: 'Квартальный этап', project: 'Проект' }

export const toOptions = <T extends string>(rec: Record<T, string | { label: string }>) =>
  (Object.keys(rec) as T[]).map((value) => {
    const v = rec[value]
    return { value, label: typeof v === 'string' ? v : v.label }
  })
