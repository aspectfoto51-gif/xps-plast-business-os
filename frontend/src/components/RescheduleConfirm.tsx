import { useEffect, useState } from 'react'
import { Alert, Button, Group, List, Loader, Modal, SimpleGrid, Stack, Text, Textarea } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import type { Task } from '../api/types'
import { fmtDate } from '../lib/format'
import { previewReschedule, type ReschedulePreview, useTaskMutations } from './taskApi'

export interface RescheduleRequest {
  task: Task
  planned_start: string | null
  planned_end: string | null
}

/** Подтверждение переноса: показывает конфликты и меняет только выбранную задачу. */
export function RescheduleConfirm({ request, onDone }: { request: RescheduleRequest | null; onDone: (saved: boolean) => void }) {
  const { update } = useTaskMutations()
  const [preview, setPreview] = useState<ReschedulePreview | null>(null)
  const [reason, setReason] = useState('')

  useEffect(() => {
    setPreview(null)
    setReason('')
    if (request) previewReschedule(request.task.id, request.planned_start, request.planned_end).then(setPreview).catch(() => onDone(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request])

  const confirm = () => {
    if (!request) return
    update.mutate(
      { id: request.task.id, version: request.task.version, planned_start: request.planned_start, planned_end: request.planned_end, reason },
      { onSuccess: () => onDone(true), onError: () => onDone(false) },
    )
  }

  return (
    <Modal opened={!!request} onClose={() => onDone(false)} title={request ? `Перенос задачи #${request.task.number}` : ''} size="lg">
      {!preview ? <Loader /> : (
        <Stack>
          <Text fw={600}>{request?.task.title}</Text>
          <SimpleGrid cols={2}>
            <div><Text size="xs" c="dimmed">Сейчас</Text><Text size="sm">{fmtDate(preview.current.planned_start)} – {fmtDate(preview.current.planned_end)}</Text></div>
            <div><Text size="xs" c="dimmed">Станет</Text><Text size="sm" fw={600}>{fmtDate(preview.proposed.planned_start)} – {fmtDate(preview.proposed.planned_end)}</Text></div>
          </SimpleGrid>
          {preview.goal && <Text size="sm">Цель: {preview.goal.title}</Text>}
          {preview.earliest_start && <Text size="sm">Ближайшая возможная дата начала: <b>{fmtDate(preview.earliest_start)}</b></Text>}
          {preview.conflicts.length > 0 ? (
            <Alert color="yellow" icon={<IconAlertTriangle />} title={`Конфликты: ${preview.conflicts.length}`}>
              <List size="sm">{preview.conflicts.map((c, i) => <List.Item key={i}>{c.message}</List.Item>)}</List>
            </Alert>
          ) : <Alert color="green">Конфликтов с зависимыми задачами нет.</Alert>}
          <Text size="sm" c="dimmed">{preview.note}</Text>
          <Textarea label="Причина переноса" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onDone(false)}>Не переносить</Button>
            <Button loading={update.isPending} onClick={confirm}>Перенести только эту задачу</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}
