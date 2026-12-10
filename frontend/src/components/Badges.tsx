import { Badge, Group, Tooltip } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import type { Priority, TaskStatus } from '../api/types'
import { PRIORITY, TASK_STATUS } from '../lib/dictionaries'

export function StatusBadge({ status }: { status: TaskStatus }) {
  const s = TASK_STATUS[status]
  return <Badge color={s.color} variant="light">{s.label}</Badge>
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  return (
    <Tooltip label={PRIORITY[priority].label}>
      <Badge color={PRIORITY[priority].color} variant="outline" size="sm">{priority}</Badge>
    </Tooltip>
  )
}

export function OverdueBadge() {
  return (
    <Badge color="red" variant="filled" leftSection={<IconAlertTriangle size={12} />}>Просрочено</Badge>
  )
}

export function TaskBadges({ status, priority, overdue }: { status: TaskStatus; priority: Priority; overdue: boolean }) {
  return (
    <Group gap={6} wrap="wrap">
      <PriorityBadge priority={priority} />
      <StatusBadge status={status} />
      {overdue && <OverdueBadge />}
    </Group>
  )
}
