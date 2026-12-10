import { Card, Group, Text } from '@mantine/core'
import { IconCalendar, IconTarget, IconUser } from '@tabler/icons-react'
import type { Task } from '../api/types'
import { fmtDate, relativeDue } from '../lib/format'
import { TaskBadges } from './Badges'

export function TaskCard({ task, onOpen, compact }: { task: Task; onOpen: (t: Task) => void; compact?: boolean }) {
  return (
    <Card
      withBorder
      padding="sm"
      radius="md"
      onClick={() => onOpen(task)}
      style={{ cursor: 'pointer', borderLeft: task.is_overdue ? '4px solid var(--mantine-color-red-6)' : undefined }}
      tabIndex={0}
      onKeyDown={(e) => e.key === 'Enter' && onOpen(task)}
      aria-label={`Задача ${task.number}: ${task.title}`}
    >
      <Group justify="space-between" wrap="nowrap" gap="xs">
        <Text fw={600} size="sm" lineClamp={2}>
          <Text span c="dimmed" size="xs">#{task.number} </Text>
          {task.title}
        </Text>
      </Group>
      <Group mt={6} gap="md">
        <TaskBadges status={task.status} priority={task.priority} overdue={task.is_overdue} />
      </Group>
      {!compact && (
        <Group mt={6} gap="md" c="dimmed">
          <Group gap={4}><IconUser size={14} /><Text size="xs">{task.assignee_name || 'не назначен'}</Text></Group>
          <Group gap={4}>
            <IconCalendar size={14} />
            <Text size="xs" c={task.is_overdue ? 'red' : undefined}>
              {fmtDate(task.planned_end)} · {relativeDue(task.planned_end)}
            </Text>
          </Group>
          {task.goal_title && (
            <Group gap={4}><IconTarget size={14} /><Text size="xs" lineClamp={1}>{task.goal_title}</Text></Group>
          )}
        </Group>
      )}
    </Card>
  )
}
