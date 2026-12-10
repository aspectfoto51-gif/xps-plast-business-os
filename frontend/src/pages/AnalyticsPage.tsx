import { useState } from 'react'
import { Badge, Button, Card, Group, Loader, SimpleGrid, Stack, Table, Tabs, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconDownload, IconPrinter } from '@tabler/icons-react'
import ReactECharts from 'echarts-for-react'
import dayjs from 'dayjs'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { fmtDate } from '../lib/format'

type Row = Record<string, string | number | null>
const num = (v: string | number | null | undefined) => (v === null || v === undefined ? null : Number(v))
const months = (rows: Row[]) => rows.map((r) => dayjs(String(r.month)).format('MMM YY'))

/** Пропуски данных — разрыв линии (null), а не ноль. */
function Chart({ rows, series, height = 260, percent }: { rows: Row[]; series: { key: string; name: string; type?: 'bar' | 'line'; color: string }[]; height?: number; percent?: boolean }) {
  return (
    <ReactECharts style={{ height }} option={{
      animationDuration: 300,
      tooltip: { trigger: 'axis', valueFormatter: (v: number | null) => (v === null || v === undefined ? 'нет данных' : percent ? `${v}%` : new Intl.NumberFormat('ru-RU').format(v)) },
      legend: { bottom: 0 }, grid: { left: 70, right: 16, top: 16, bottom: 40 },
      xAxis: { type: 'category', data: months(rows) }, yAxis: { type: 'value', ...(percent ? { max: 100 } : {}) },
      series: series.map((s) => ({ name: s.name, type: s.type ?? 'line', data: rows.map((r) => num(r[s.key])), connectNulls: false, itemStyle: { color: s.color }, symbolSize: 6 })),
    }} />
  )
}

function useSection(section: string) {
  return useQuery({ queryKey: ['analytics', section], queryFn: () => api<{ months: Row[]; by_manager?: Row[]; by_source?: Row[] }>(`/analytics/${section}/`) })
}

function ExportButton({ section }: { section: string }) {
  return <Button size="xs" variant="light" leftSection={<IconDownload size={14} />} component="a" href={`/api/v1/analytics/${section}/?export=csv`}>Выгрузить CSV</Button>
}

function SalesA() {
  const q = useSection('sales')
  if (!q.data) return <Loader />
  const r = q.data.months
  return (
    <Stack>
      <Group justify="end"><ExportButton section="sales" /></Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Card withBorder><Text fw={600}>Лиды и выигранные сделки</Text><Chart rows={r} series={[{ key: 'leads', name: 'Новые сделки', type: 'bar', color: '#74c0fc' }, { key: 'won', name: 'Выиграно', type: 'bar', color: '#40c057' }]} /></Card>
        <Card withBorder><Text fw={600}>Конверсия, %</Text><Chart rows={r} percent series={[{ key: 'conversion_pct', name: 'Выиграно / закрыто', color: '#7950f2' }]} /></Card>
        <Card withBorder><Text fw={600}>Выручка по отгрузке, ₽</Text><Chart rows={r} series={[{ key: 'revenue', name: 'Выручка без НДС', type: 'bar', color: '#228be6' }, { key: 'avg_check', name: 'Средний чек', color: '#f76707' }]} /></Card>
        <Card withBorder><Text fw={600}>Объём, м²</Text><Chart rows={r} series={[{ key: 'area_m2', name: 'Отгружено м²', type: 'bar', color: '#15aabf' }]} /></Card>
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder><Text fw={600} mb="xs">Каналы привлечения</Text>
          <Table><Table.Thead><Table.Tr><Table.Th>Источник</Table.Th><Table.Th>Сделок</Table.Th><Table.Th>Выиграно</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{q.data.by_source?.map((s) => <Table.Tr key={String(s.source)}><Table.Td>{s.source}</Table.Td><Table.Td>{s.deals}</Table.Td><Table.Td>{s.won}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
          <Text size="xs" c="dimmed" mt="xs">Стоимость лида появится, когда расходы на рекламу будут разнесены по каналам.</Text>
        </Card>
        <Card withBorder><Text fw={600} mb="xs">Заказы по менеджерам</Text>
          <Table><Table.Tbody>{q.data.by_manager?.map((m) => <Table.Tr key={String(m.manager)}><Table.Td>{m.manager}</Table.Td><Table.Td>{m.orders}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
        </Card>
      </SimpleGrid>
    </Stack>
  )
}

function ProductionA() {
  const q = useSection('production')
  if (!q.data) return <Loader />
  const r = q.data.months
  return (
    <Stack>
      <Group justify="end"><ExportButton section="production" /></Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Card withBorder><Text fw={600}>План и факт выпуска, м²</Text><Chart rows={r} series={[{ key: 'plan_m2', name: 'План', type: 'bar', color: '#a5d8ff' }, { key: 'fact_m2', name: 'Факт', type: 'bar', color: '#228be6' }]} /></Card>
        <Card withBorder><Text fw={600}>Заказы в срок и брак, %</Text><Chart rows={r} percent series={[{ key: 'on_time_pct', name: 'В срок', color: '#40c057' }, { key: 'scrap_pct', name: 'Брак', color: '#fa5252' }]} /></Card>
      </SimpleGrid>
    </Stack>
  )
}

function ProcurementA() {
  const q = useSection('procurement')
  if (!q.data) return <Loader />
  return (
    <Stack>
      <Group justify="end"><ExportButton section="procurement" /></Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Card withBorder><Text fw={600}>Поставки вовремя, %</Text><Chart rows={q.data.months} percent series={[{ key: 'on_time_pct', name: 'Вовремя', color: '#40c057' }]} /></Card>
        <Card withBorder><Text fw={600}>Фактический срок поставки, дней</Text><Chart rows={q.data.months} series={[{ key: 'avg_lead_days', name: 'Средний срок', color: '#f76707' }]} /></Card>
      </SimpleGrid>
    </Stack>
  )
}

function FinanceA() {
  const q = useSection('finance')
  if (!q.data) return <Loader />
  const r = q.data.months
  return (
    <Stack>
      <Group justify="end"><ExportButton section="finance" /></Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Card withBorder><Text fw={600}>ДДС по месяцам, ₽</Text><Chart rows={r} series={[{ key: 'inflow', name: 'Поступления', type: 'bar', color: '#40c057' }, { key: 'outflow', name: 'Выплаты', type: 'bar', color: '#fa5252' }, { key: 'closing', name: 'Остаток', color: '#228be6' }]} /></Card>
        <Card withBorder><Text fw={600}>P&L по месяцам, ₽</Text><Chart rows={r} series={[{ key: 'revenue', name: 'Выручка', type: 'bar', color: '#74c0fc' }, { key: 'gross_profit', name: 'Валовая прибыль', color: '#40c057' }, { key: 'net_profit', name: 'Чистая прибыль', color: '#7950f2' }]} /></Card>
      </SimpleGrid>
      <Text size="xs" c="dimmed">Месяц, где себестоимость неизвестна, показан разрывом линии, а не нулём.</Text>
    </Stack>
  )
}

function StrategyA() {
  const q = useSection('strategy')
  if (!q.data) return <Loader />
  return (
    <Stack>
      <Group justify="end"><ExportButton section="strategy" /></Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Card withBorder><Text fw={600}>Задачи со сроком в месяце</Text><Chart rows={q.data.months} series={[{ key: 'tasks_due', name: 'Со сроком', type: 'bar', color: '#a5d8ff' }, { key: 'done', name: 'Выполнено', type: 'bar', color: '#40c057' }]} /></Card>
        <Card withBorder><Text fw={600}>Доля просроченных, %</Text><Chart rows={q.data.months} percent series={[{ key: 'late_pct', name: 'Просрочено', color: '#fa5252' }]} /></Card>
      </SimpleGrid>
      <Text size="sm">Динамика KPI и версии плана — в разделе <Link to="/strategy">Стратегия</Link>.</Text>
    </Stack>
  )
}

interface Weekly { start: string; end: string; sections: { key: string; title: string; items: { label: string; value: string | number }[]; list?: { title: string; level: string; message: string; link: string }[] }[] }

function WeeklyReport() {
  const [end, setEnd] = useState(dayjs().format('YYYY-MM-DD'))
  const q = useQuery({ queryKey: ['weekly', end], queryFn: () => api<Weekly>('/reports/weekly/', { params: { end } }) })
  const d = q.data
  return (
    <Stack>
      <Group justify="space-between" className="no-print">
        <Group gap="xs">
          <Button size="xs" variant="default" onClick={() => setEnd(dayjs(end).subtract(7, 'day').format('YYYY-MM-DD'))}>← Неделя раньше</Button>
          <Button size="xs" variant="default" disabled={end >= dayjs().format('YYYY-MM-DD')} onClick={() => setEnd(dayjs(end).add(7, 'day').format('YYYY-MM-DD'))}>Позже →</Button>
        </Group>
        <Button size="xs" variant="light" leftSection={<IconPrinter size={14} />} onClick={() => window.print()}>Печать / PDF</Button>
      </Group>
      {!d ? <Loader /> : (
        <>
          <Title order={3}>Сводка за {fmtDate(d.start)} – {fmtDate(d.end)}</Title>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            {d.sections.map((s) => (
              <Card key={s.key} withBorder>
                <Text fw={600} mb="xs">{s.title}</Text>
                <Table><Table.Tbody>{s.items.map((i) => <Table.Tr key={i.label}><Table.Td>{i.label}</Table.Td><Table.Td ta="right" fw={600}>{i.value}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
                {s.list?.map((x) => (
                  <Text key={x.title} size="sm" mt={4} component="div"><Badge size="xs" color={x.level === 'critical' ? 'red' : x.level === 'warning' ? 'yellow' : 'blue'} mr={4}>{x.level === 'critical' ? 'критично' : x.level === 'warning' ? 'внимание' : 'инфо'}</Badge>{x.title}</Text>
                ))}
              </Card>
            ))}
          </SimpleGrid>
          <Text size="xs" c="dimmed">Сводка приходит в Telegram по понедельникам, если он привязан. Разделы показываются по правам получателя.</Text>
        </>
      )}
    </Stack>
  )
}

export function AnalyticsPage() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const tabs = [
    { value: 'weekly', label: 'Недельная сводка', el: <WeeklyReport />, ok: true },
    { value: 'sales', label: 'Продажи', el: <SalesA />, ok: can('sales.view') },
    { value: 'production', label: 'Производство', el: <ProductionA />, ok: can('production.view') },
    { value: 'procurement', label: 'Закупки', el: <ProcurementA />, ok: can('procurement.view') },
    { value: 'finance', label: 'Финансы', el: <FinanceA />, ok: can('finance.view') },
    { value: 'strategy', label: 'Стратегия', el: <StrategyA />, ok: can('strategy.view') },
  ].filter((t) => t.ok)
  return (
    <Stack>
      <Title order={2}>Аналитика</Title>
      <Tabs value={params.get('tab') ?? 'weekly'} onChange={(t) => setParams({ tab: t ?? 'weekly' })} keepMounted={false}>
        <Tabs.List className="no-print">{tabs.map((t) => <Tabs.Tab key={t.value} value={t.value}>{t.label}</Tabs.Tab>)}</Tabs.List>
        {tabs.map((t) => <Tabs.Panel key={t.value} value={t.value} pt="md">{t.el}</Tabs.Panel>)}
      </Tabs>
    </Stack>
  )
}

