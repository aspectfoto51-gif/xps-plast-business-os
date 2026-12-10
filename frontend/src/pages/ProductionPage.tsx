import { useState } from 'react'
import { Alert, Badge, Card, Drawer, Group, Loader, ScrollArea, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from 'echarts-for-react'
import dayjs from 'dayjs'
import { api, type Paginated } from '../api/client'
import { type Job, JOB_STATUS, KeyValue, qty, StatusPill, Tile } from '../features/common'
import { JobActions, MaterialsTable } from '../features/jobs'
import { fmtDate, fmtDateTime } from '../lib/format'

interface LoadDay { date: string; workday: boolean; available_hours: number; planned_hours: number; potential_hours: number; load_pct: number | null; status: string }
interface Load { resource: { id: string; name: string }; days: LoadDay[]; total_load_pct: number | null; has_missing_norms: boolean }
interface Summary {
  queue: number; in_progress: number; planned: number; done_month: number; output_m2_month: number; scrap_m2_month: number
  load_14d_pct: number | null; load_has_missing_norms: boolean; shortage_jobs: number; late_jobs: number
}

export function LoadChart({ days = 14, height = 300 }: { days?: number; height?: number }) {
  const q = useQuery({ queryKey: ['production-load', days], queryFn: () => api<Load>('/production/load/', { params: { days } }) })
  if (!q.data) return <Loader />
  const d = q.data.days
  return (
    <Stack gap={4}>
      {q.data.has_missing_norms && <Alert color="gray" p="xs">Серые дни: по части заданий нет норматива производительности — загрузка не рассчитана. Заполните нормативы в справочнике.</Alert>}
      <ReactECharts style={{ height }} option={{
        animationDuration: 300,
        tooltip: {
          trigger: 'axis',
          formatter: (ps: { dataIndex: number }[]) => {
            const r = d[ps[0].dataIndex]
            return `${dayjs(r.date).format('dd, DD.MM')}<br/>Загрузка: ${r.status === 'no_data' ? 'нет данных' : r.load_pct === null ? '—' : r.load_pct + '%'}` +
              `<br/>Заказы: ${r.planned_hours} ч из ${r.available_hours} ч<br/>Потенциальные сделки: ${r.potential_hours} ч`
          },
        },
        legend: { bottom: 0 },
        grid: { left: 40, right: 16, top: 16, bottom: 56 },
        xAxis: { type: 'category', data: d.map((r) => dayjs(r.date).format('dd DD.MM')) },
        yAxis: { type: 'value', name: 'часы' },
        series: [
          { name: 'Подтверждённые заказы', type: 'bar', stack: 'h', data: d.map((r) => ({
            value: Number(r.planned_hours), itemStyle: { color: r.status === 'no_data' ? '#adb5bd' : r.status === 'overload' ? '#fa5252' : '#228be6' } })) },
          { name: 'Потенциальные сделки', type: 'bar', stack: 'h', data: d.map((r) => Number(r.potential_hours)), itemStyle: { color: '#a5d8ff', decal: { symbol: 'rect', dashArrayX: [1, 0], dashArrayY: [2, 4], rotation: -0.8 } } },
          { name: 'Доступно', type: 'line', step: 'middle', data: d.map((r) => Number(r.available_hours)), itemStyle: { color: '#2b8a3e' }, symbol: 'none' },
        ],
      }} />
    </Stack>
  )
}

function JobDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ['production-jobs', id], queryFn: () => api<Job>(`/production-jobs/${id}/`), enabled: !!id })
  const j = q.data
  return (
    <Drawer opened={!!id} onClose={onClose} position="right" size="xl"
      title={j && <Group gap="sm"><Text fw={700} size="lg" component="span">Заказ {j.order_number}</Text><StatusPill map={JOB_STATUS} status={j.status} label={j.status_label} /></Group>}>
      {!j ? <Loader /> : (
        <Stack>
          {j.spec_changed && <Alert color="orange">Спецификация изменена после принятия — проверьте позиции и перепланируйте.</Alert>}
          {j.is_late && <Alert color="red">Задание не успевает к обещанному сроку {fmtDate(j.order_due_date)}.</Alert>}
          <JobActions job={j} />
          <Card withBorder>
            <Stack gap={4}>
              <KeyValue label="Клиент">{j.customer_name}</KeyValue>
              <KeyValue label="Обещанный срок">{fmtDate(j.order_due_date)}</KeyValue>
              <KeyValue label="План">{j.planned_start ? `${fmtDate(j.planned_start)} – ${fmtDate(j.planned_end)}` : 'не запланировано'}</KeyValue>
              <KeyValue label="Площадь">{qty(j.planned_area_m2, 'м²')}</KeyValue>
              <KeyValue label="Требуемые часы">{j.required_hours ? qty(j.required_hours, 'ч') : 'нет норматива'}</KeyValue>
              <KeyValue label="Ответственный">{j.responsible_name ?? '—'}</KeyValue>
              {j.actual_start && <KeyValue label="Начато">{fmtDateTime(j.actual_start)}</KeyValue>}
              {j.actual_end && <KeyValue label="Завершено">{fmtDateTime(j.actual_end)}</KeyValue>}
              {j.good_output_m2 && <KeyValue label="Выпуск / брак">{qty(j.good_output_m2, 'м²')} / {qty(j.scrap_m2, 'м²')} {j.scrap_reason}</KeyValue>}
              {j.override_reason && <KeyValue label="Старт без сырья">{j.override_reason}</KeyValue>}
            </Stack>
          </Card>
          <Text fw={600}>Панели</Text>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>Тип</Table.Th><Table.Th>Размер, мм</Table.Th><Table.Th>Цвет</Table.Th><Table.Th>Шт.</Table.Th><Table.Th>м²</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {j.items.map((it, i) => (
                <Table.Tr key={i}><Table.Td>{it.product_type}</Table.Td><Table.Td>{it.length_mm}×{it.width_mm}×{it.thickness_mm ?? '—'}</Table.Td>
                  <Table.Td>{it.color}</Table.Td><Table.Td>{it.quantity}</Table.Td><Table.Td>{qty(it.area_m2)}</Table.Td></Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          <Text fw={600}>Сырьё</Text>
          <MaterialsTable job={j} />
        </Stack>
      )}
    </Drawer>
  )
}

const SCOPES: Record<string, string> = {
  queue: 'queue', plan: 'accepted,planned,paused', work: 'in_progress', done: 'done', returned: 'returned,cancelled',
}

export function ProductionPage() {
  const [scope, setScope] = useState('queue')
  const [open, setOpen] = useState<string | null>(null)
  const summary = useQuery({ queryKey: ['production-summary'], queryFn: () => api<Summary>('/production/summary/') })
  const jobs = useQuery({
    queryKey: ['production-jobs', scope],
    queryFn: () => api<Paginated<Job>>('/production-jobs/', { params: { status__in: SCOPES[scope], page_size: 200 } }),
  })
  const s = summary.data
  return (
    <Stack>
      <Title order={2}>Производство</Title>
      {s && (
        <SimpleGrid cols={{ base: 2, md: 4, lg: 7 }}>
          <Tile label="Новые заказы" value={s.queue} hint="ждут принятия" color={s.queue ? 'violet' : undefined} />
          <Tile label="В плане" value={s.planned} />
          <Tile label="В работе" value={s.in_progress} />
          <Tile label="Загрузка 14 дней" value={s.load_14d_pct === null ? 'нет данных' : `${s.load_14d_pct}%`} hint={s.load_has_missing_norms ? 'часть нормативов не заполнена' : undefined} />
          <Tile label="Выпуск за месяц" value={qty(s.output_m2_month, 'м²')} hint={`брак ${qty(s.scrap_m2_month, 'м²')}`} />
          <Tile label="Не хватает сырья" value={s.shortage_jobs} color={s.shortage_jobs ? 'red' : undefined} hint="заданий" />
          <Tile label="Не успевают к сроку" value={s.late_jobs} color={s.late_jobs ? 'red' : undefined} hint="заданий" />
        </SimpleGrid>
      )}
      <Card withBorder>
        <Text fw={600}>Загрузка цеха на 14 дней</Text>
        <LoadChart />
      </Card>
      <SegmentedControl value={scope} onChange={setScope} w="fit-content" data={[
        { value: 'queue', label: `Новые${s?.queue ? ` (${s.queue})` : ''}` }, { value: 'plan', label: 'В плане' },
        { value: 'work', label: 'В работе' }, { value: 'done', label: 'Готово' }, { value: 'returned', label: 'Возвращены/отменены' },
      ]} />
      <ScrollArea>
        <Table highlightOnHover miw={820}>
          <Table.Thead><Table.Tr><Table.Th>Заказ</Table.Th><Table.Th>Клиент</Table.Th><Table.Th>Статус</Table.Th><Table.Th>м²</Table.Th>
            <Table.Th>Часы</Table.Th><Table.Th>План</Table.Th><Table.Th>Срок клиенту</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {jobs.data?.results.map((j) => (
              <Table.Tr key={j.id} style={{ cursor: 'pointer' }} onClick={() => setOpen(j.id)}>
                <Table.Td fw={600}>{j.order_number}{j.spec_changed && <Badge color="orange" size="xs" ml={4}>изм.</Badge>}</Table.Td>
                <Table.Td>{j.customer_name}</Table.Td>
                <Table.Td><StatusPill map={JOB_STATUS} status={j.status} label={j.status_label} /></Table.Td>
                <Table.Td>{qty(j.planned_area_m2)}</Table.Td>
                <Table.Td>{j.required_hours ? qty(j.required_hours) : <Badge color="gray" size="xs">нет норматива</Badge>}</Table.Td>
                <Table.Td>{j.planned_start ? `${fmtDate(j.planned_start)} – ${fmtDate(j.planned_end)}` : '—'}</Table.Td>
                <Table.Td c={j.is_late ? 'red' : undefined}>{fmtDate(j.order_due_date)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
      {jobs.data?.results.length === 0 && <Text c="dimmed" ta="center">Здесь пусто</Text>}
      <JobDrawer id={open} onClose={() => setOpen(null)} />
    </Stack>
  )
}
