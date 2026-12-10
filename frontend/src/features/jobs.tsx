/** Действия с производственным заданием: общие для страницы производства и режима цеха. */
import { useState } from 'react'
import { Alert, Badge, Button, Group, Modal, NumberInput, Select, Stack, Table, Text, Textarea } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { fmtDate, toIsoDate } from '../lib/format'
import { type Job, qty, useCommand } from './common'

const INVALIDATE = [['production-jobs'], ['production-summary'], ['production-load'], ['orders'], ['stock-balances']]

export const SCRAP_REASONS = ['Расслоение', 'Скол / вмятина', 'Брак металла / FRP', 'Неверный размер', 'Ошибка клея', 'Другое']

export function MaterialsTable({ job }: { job: Job }) {
  if (!job.materials) return null
  if (job.materials.length === 0) return <Text size="sm" c="dimmed">Нет спецификации материалов (BOM) для этих панелей.</Text>
  return (
    <Table>
      <Table.Thead><Table.Tr><Table.Th>Материал</Table.Th><Table.Th>Нужно</Table.Th><Table.Th>На складе</Table.Th>
        <Table.Th>Доступно для заказа</Table.Th><Table.Th>Не хватает</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>
        {job.materials.map((m) => (
          <Table.Tr key={m.material_id}>
            <Table.Td>{m.material}</Table.Td><Table.Td>{qty(m.need, m.unit)}</Table.Td><Table.Td>{qty(m.on_hand)}</Table.Td>
            <Table.Td>{qty(m.available)}</Table.Td>
            <Table.Td>{Number(m.shortage) > 0 ? <Badge color="red">{qty(m.shortage, m.unit)}</Badge> : <Badge color="green">хватает</Badge>}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}

/** Предлагаемое окончание: требуемые часы / 8 ч в день по рабочим дням (пн–пт). */
function suggestEnd(start: string | null, hours: string | null): string | null {
  if (!start) return null
  let days = Math.max(1, Math.ceil(Number(hours || 8) / 8))
  const d = new Date(start)
  while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1)
  while (--days > 0) {
    d.setDate(d.getDate() + 1)
    while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1)
  }
  return toIsoDate(d)
}

export function AcceptModal({ job, opened, onClose }: { job: Job; opened: boolean; onClose: () => void }) {
  const cmd = useCommand(INVALIDATE, 'Задание принято и поставлено в план')
  const resources = useQuery({ queryKey: ['resources'], queryFn: () => api<{ id: string; name: string }[]>('/resources/') })
  const [start, setStart] = useState<string | null>(job.planned_start ?? toIsoDate(new Date()))
  const [end, setEnd] = useState<string | null>(job.planned_end ?? suggestEnd(start, job.required_hours))
  const [resource, setResource] = useState<string | null>(null)
  return (
    <Modal opened={opened} onClose={onClose} title={`Принять заказ ${job.order_number}`}>
      <Stack>
        <Text size="sm">Требуется: {job.required_hours ? `${qty(job.required_hours)} ч` : 'нет норматива — часы не рассчитаны'} ·
          {' '}обещанный срок {fmtDate(job.order_due_date)}</Text>
        <Select label="Участок / линия" data={(resources.data ?? []).map((r) => ({ value: r.id, label: r.name }))} value={resource}
          onChange={setResource} placeholder="по умолчанию" clearable />
        <Group grow>
          <DatePickerInput label="Начало" valueFormat="DD.MM.YYYY" value={start} onChange={(d) => setStart(toIsoDate(d))} />
          <DatePickerInput label="Окончание" valueFormat="DD.MM.YYYY" value={end} onChange={(d) => setEnd(toIsoDate(d))} />
        </Group>
        {end && job.order_due_date && end > job.order_due_date && (
          <Alert color="orange">Окончание позже обещанного клиенту срока. Предупредите менеджера.</Alert>
        )}
        <Text size="xs" c="dimmed">После принятия сырьё по спецификации будет зарезервировано.</Text>
        <Button loading={cmd.isPending} disabled={!start || !end}
          onClick={() => cmd.mutate({ path: `/production-jobs/${job.id}/accept/`, body: { planned_start: start, planned_end: end, resource } }, { onSuccess: onClose })}>
          Принять в план
        </Button>
      </Stack>
    </Modal>
  )
}

export function ReturnModal({ job, opened, onClose }: { job: Job; opened: boolean; onClose: () => void }) {
  const cmd = useCommand(INVALIDATE, 'Заказ возвращён в продажи')
  const [reason, setReason] = useState('')
  return (
    <Modal opened={opened} onClose={onClose} title="Вернуть в продажи">
      <Stack>
        <Textarea label="Что не так с заказом" required value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={3} />
        <Button color="red" disabled={!reason.trim()} loading={cmd.isPending}
          onClick={() => cmd.mutate({ path: `/production-jobs/${job.id}/return/`, body: { reason } }, { onSuccess: onClose })}>Вернуть</Button>
      </Stack>
    </Modal>
  )
}

export function StartButton({ job, size = 'sm' }: { job: Job; size?: string }) {
  const { me, can } = useAuth()
  const cmd = useCommand(INVALIDATE)
  const [shortage, setShortage] = useState(false)
  const [reason, setReason] = useState('')
  const start = (override_reason?: string) =>
    cmd.mutate({ path: `/production-jobs/${job.id}/start/`, body: override_reason ? { override_reason } : {}, idem: true }, {
      onSuccess: () => setShortage(false),
      onError: (e) => { if (e instanceof ApiError && e.code === 'shortage') setShortage(true) },
    })
  const mayOverride = can('production.override') || me?.roles.some((r) => r.code === 'owner')
  return (
    <>
      <Button size={size} color="orange" loading={cmd.isPending} onClick={() => start()}>Начать</Button>
      <Modal opened={shortage} onClose={() => setShortage(false)} title="Не хватает сырья">
        <Stack>
          <Text size="sm">По заданию {job.order_number} не хватает материалов. Старт возможен только с указанием причины и только руководителем.</Text>
          {mayOverride ? (
            <>
              <Textarea label="Причина старта без полного сырья" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
              <Button color="orange" disabled={!reason.trim()} onClick={() => start(reason)}>Начать под мою ответственность</Button>
            </>
          ) : <Alert color="red">Обратитесь к руководителю производства.</Alert>}
        </Stack>
      </Modal>
    </>
  )
}

export function CompleteModal({ job, opened, onClose, big }: { job: Job; opened: boolean; onClose: () => void; big?: boolean }) {
  const cmd = useCommand(INVALIDATE, 'Выпуск записан, сырьё списано')
  const [good, setGood] = useState<number | string>(Number(job.planned_area_m2).toFixed(2))
  const [scrap, setScrap] = useState<number | string>(0)
  const [reason, setReason] = useState<string | null>(null)
  const size = big ? 'xl' : 'sm'
  return (
    <Modal opened={opened} onClose={onClose} title={`Завершить: заказ ${job.order_number}`} size={big ? 'lg' : 'md'}>
      <Stack>
        <NumberInput size={size} label="Годные панели, м²" value={good} onChange={setGood} min={0} decimalScale={2} />
        <NumberInput size={size} label="Брак, м²" value={scrap} onChange={setScrap} min={0} decimalScale={2} />
        {Number(scrap) > 0 && <Select size={size} label="Причина брака" data={SCRAP_REASONS} value={reason} onChange={setReason} />}
        <Text size="sm" c="dimmed">План: {qty(job.planned_area_m2, 'м²')}. Сырьё будет списано по спецификации.</Text>
        <Button size={size} color="green" loading={cmd.isPending} disabled={good === '' || (Number(scrap) > 0 && !reason)}
          onClick={() => cmd.mutate({ path: `/production-jobs/${job.id}/complete/`, idem: true,
            body: { good_output_m2: String(good), scrap_m2: String(scrap || 0), scrap_reason: reason ?? '' } }, { onSuccess: onClose })}>
          Записать выпуск
        </Button>
      </Stack>
    </Modal>
  )
}

export function JobActions({ job, big }: { job: Job; big?: boolean }) {
  const { can } = useAuth()
  const [modal, setModal] = useState<'accept' | 'return' | 'complete' | null>(null)
  const pause = useCommand(INVALIDATE, 'Задание приостановлено')
  if (!can('production.edit')) return null
  const size = big ? 'xl' : 'sm'
  return (
    <Group gap="xs">
      {['queue', 'accepted', 'planned'].includes(job.status) && !big && (
        <>
          <Button size={size} onClick={() => setModal('accept')}>{job.status === 'queue' ? 'Принять' : 'Перепланировать'}</Button>
          <Button size={size} variant="light" color="red" onClick={() => setModal('return')}>Вернуть в продажи</Button>
        </>
      )}
      {['planned', 'accepted', 'paused'].includes(job.status) && <StartButton job={job} size={size} />}
      {job.status === 'in_progress' && (
        <>
          <Button size={size} color="green" onClick={() => setModal('complete')}>Завершить</Button>
          <Button size={size} variant="light" color="yellow" loading={pause.isPending}
            onClick={() => pause.mutate({ path: `/production-jobs/${job.id}/pause/`, body: { reason: 'остановка' } })}>Пауза</Button>
        </>
      )}
      {modal === 'accept' && <AcceptModal job={job} opened onClose={() => setModal(null)} />}
      {modal === 'return' && <ReturnModal job={job} opened onClose={() => setModal(null)} />}
      {modal === 'complete' && <CompleteModal job={job} opened big={big} onClose={() => setModal(null)} />}
    </Group>
  )
}
