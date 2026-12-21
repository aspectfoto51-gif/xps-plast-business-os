import { useState } from 'react'
import {
  ActionIcon, Alert, Badge, Button, Card, FileInput, Group, Loader, Modal, NumberInput, ScrollArea, SegmentedControl,
  Select, SimpleGrid, Slider, Stack, Switch, Table, Tabs, Text, Textarea, TextInput, Title, Tooltip,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconArrowBackUp, IconArrowsExchange, IconCheck, IconFileImport, IconPlus } from '@tabler/icons-react'
import ReactECharts from 'echarts-for-react'
import dayjs from 'dayjs'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { KeyValue, money, showError, Tile, useCommand } from '../features/common'
import { fmtDate, toIsoDate } from '../lib/format'
import { EmptyDictHint, QuickAdd } from '../features/Dictionaries'

interface Account { id: string; name: string; kind: string; opening_balance: string; opening_date: string; balance: string | null; version: number }
interface Category { id: string; name: string; direction: 'in' | 'out'; group: string; group_label: string }
interface Tx {
  id: string; account: string; account_name: string; date: string; direction: 'in' | 'out'; amount: string; category: string | null
  category_name: string | null; counterparty: string; order_number: string | null; comment: string; is_transfer: boolean
  reversal_of: string | null; is_reversed: boolean; author: string | null
}
interface Planned {
  id: string; direction: 'in' | 'out'; amount: string; paid_amount: string; remaining: string; date: string; original_date: string | null
  account: string | null; category: string | null; category_name: string | null; counterparty: string; order: string | null
  order_number: string | null; mandatory: boolean; confidence: string; status: string; status_label: string; comment: string
  is_overdue: boolean; version: number
}
interface FDay { date: string; inflow: string; outflow: string; balance: string; balance_with_probable: string }
interface Forecast {
  scenario: string; horizon: number; start_balance: string; buffer: string; days: FDay[]; first_gap_date: string | null
  min_balance: string; min_date: string; max_shortage: string; buffer_breach_date: string | null
  overdue_incoming: { date: string; amount: string; label: string }[]
  items: { date: string; direction: string; amount: string; label: string; kind: string; confirmed: boolean }[]
  assumptions: string[]
}

const DIR = { in: { label: 'Поступление', color: 'green' }, out: { label: 'Выплата', color: 'red' } }
const signedMoney = (d: 'in' | 'out', v: string) => (d === 'in' ? '+' : '−') + money(v)
const monthStart = () => dayjs().startOf('month').format('YYYY-MM-DD')
const todayIso = () => dayjs().format('YYYY-MM-DD')

const useAccounts = () => useQuery({ queryKey: ['accounts'], queryFn: () => api<Account[]>('/accounts/') })
const useCategories = () => useQuery({ queryKey: ['finance-categories'], queryFn: () => api<Category[]>('/finance-categories/') })

function Period({ value, onChange }: { value: [string, string]; onChange: (v: [string, string]) => void }) {
  const presets: Record<string, [string, string]> = {
    month: [monthStart(), todayIso()],
    prev: [dayjs().subtract(1, 'month').startOf('month').format('YYYY-MM-DD'), dayjs().subtract(1, 'month').endOf('month').format('YYYY-MM-DD')],
    quarter: [dayjs().subtract(2, 'month').startOf('month').format('YYYY-MM-DD'), todayIso()],
    year: [dayjs().startOf('year').format('YYYY-MM-DD'), todayIso()],
  }
  return (
    <Group>
      <SegmentedControl size="xs" data={[{ value: 'month', label: 'Этот месяц' }, { value: 'prev', label: 'Прошлый' }, { value: 'quarter', label: '3 месяца' }, { value: 'year', label: 'Год' }]}
        value={Object.entries(presets).find(([, p]) => p[0] === value[0] && p[1] === value[1])?.[0] ?? ''} onChange={(k) => onChange(presets[k])} />
      <DatePickerInput type="range" size="xs" valueFormat="DD.MM.YYYY" value={value} w={230}
        onChange={(v) => v[0] && v[1] && onChange([toIsoDate(v[0])!, toIsoDate(v[1])!])} />
    </Group>
  )
}

/* ---------- Операции ---------- */

function TxForm({ onClose, planned }: { onClose: () => void; planned?: Planned }) {
  const accounts = useAccounts()
  const cats = useCategories()
  const cmd = useCommand([['transactions'], ['accounts'], ['planned-payments'], ['finance']], 'Операция проведена')
  const [v, setV] = useState({
    account: planned?.account ?? null as string | null, date: todayIso() as string | null, direction: planned?.direction ?? 'out' as 'in' | 'out',
    amount: planned ? Number(planned.remaining) : '' as number | string, category: planned?.category ?? null as string | null,
    counterparty: planned?.counterparty ?? '', comment: '',
  })
  return (
    <Modal opened onClose={onClose} title={planned ? 'Отметить оплату' : 'Новая операция'}>
      <Stack>
        {planned && <Alert color="blue">Платёж погасит план «{planned.counterparty || planned.category_name}» на {money(planned.remaining)}. Можно ввести меньшую сумму — остаток останется в плане.</Alert>}
        {!planned && <SegmentedControl data={[{ value: 'out', label: 'Выплата' }, { value: 'in', label: 'Поступление' }]} value={v.direction}
          onChange={(d) => setV({ ...v, direction: d as 'in' | 'out', category: null })} />}
        <Group gap="xs" align="end" wrap="nowrap">
          <Select label="Счёт" required style={{ flex: 1 }} nothingFoundMessage="Нет счетов" data={(accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))} value={v.account} onChange={(account) => setV({ ...v, account })} />
          <QuickAdd dictKey="accounts" onCreated={(r) => setV((s) => ({ ...s, account: r.id }))} />
        </Group>
        <EmptyDictHint dictKey="accounts" show={!!accounts.data && accounts.data.length === 0} />
        <Group grow>
          <DatePickerInput label="Дата движения денег" valueFormat="DD.MM.YYYY" value={v.date} onChange={(d) => setV({ ...v, date: toIsoDate(d) })} />
          <NumberInput label="Сумма, ₽" value={v.amount} min={0} thousandSeparator=" " decimalScale={2} onChange={(amount) => setV({ ...v, amount })} />
        </Group>
        <Select label="Статья" searchable value={v.category} onChange={(category) => setV({ ...v, category })}
          data={(cats.data ?? []).filter((c) => c.direction === v.direction).map((c) => ({ value: c.id, label: c.name }))} />
        <TextInput label="Контрагент" value={v.counterparty} onChange={(e) => setV({ ...v, counterparty: e.currentTarget.value })} />
        <Textarea label="Комментарий" value={v.comment} onChange={(e) => setV({ ...v, comment: e.currentTarget.value })} />
        <Button loading={cmd.isPending} disabled={!v.account || !v.amount}
          onClick={() => cmd.mutate({ path: '/transactions/', idem: true, body: { ...v, amount: String(v.amount), planned_payment: planned?.id ?? null } }, { onSuccess: onClose })}>
          Провести
        </Button>
      </Stack>
    </Modal>
  )
}

function TransferForm({ onClose }: { onClose: () => void }) {
  const accounts = useAccounts()
  const cmd = useCommand([['transactions'], ['accounts']], 'Перевод проведён')
  const [v, setV] = useState({ from_account: null as string | null, to_account: null as string | null, amount: '' as number | string, date: todayIso() as string | null, comment: '' })
  const opts = (accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))
  return (
    <Modal opened onClose={onClose} title="Перевод между своими счетами">
      <Stack>
        <Text size="sm" c="dimmed">Перевод не является доходом или расходом и не попадает в ДДС и P&L компании.</Text>
        <Group grow>
          <Select label="Откуда" data={opts} value={v.from_account} onChange={(from_account) => setV({ ...v, from_account })} />
          <Select label="Куда" data={opts} value={v.to_account} onChange={(to_account) => setV({ ...v, to_account })} />
        </Group>
        <Group grow>
          <NumberInput label="Сумма, ₽" value={v.amount} min={0} thousandSeparator=" " onChange={(amount) => setV({ ...v, amount })} />
          <DatePickerInput label="Дата" valueFormat="DD.MM.YYYY" value={v.date} onChange={(d) => setV({ ...v, date: toIsoDate(d) })} />
        </Group>
        <Button loading={cmd.isPending} disabled={!v.from_account || !v.to_account || !v.amount}
          onClick={() => cmd.mutate({ path: '/transactions/transfer/', idem: true, body: { ...v, amount: String(v.amount) } }, { onSuccess: onClose })}>Перевести</Button>
      </Stack>
    </Modal>
  )
}

interface PreviewRow { line: number; date: string | null; direction: 'in' | 'out'; amount: string | null; counterparty: string; comment: string; category: string | null; status: string; errors: string[] }

function ImportForm({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient()
  const accounts = useAccounts()
  const cats = useCategories()
  const [account, setAccount] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<{ rows: PreviewRow[]; ok: number; duplicates: number; errors: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const load = async () => {
    if (!account || !file) return
    setBusy(true)
    try {
      const fd = new FormData(); fd.append('account', account); fd.append('file', file)
      const csrf = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='))?.split('=')[1] ?? ''
      const res = await fetch('/api/v1/transactions/import-preview/', { method: 'POST', body: fd, credentials: 'include', headers: { 'X-CSRFToken': csrf } })
      const data = await res.json()
      if (!res.ok) throw new ApiError(res.status, data)
      setPreview(data)
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const confirm = async () => {
    setBusy(true)
    try {
      const r = await api<{ created: number }>('/transactions/import-confirm/', { method: 'POST', body: { account, rows: preview!.rows.filter((x) => x.status === 'ok') } })
      notifications.show({ color: 'green', message: `Загружено операций: ${r.created}` })
      qc.invalidateQueries({ queryKey: ['transactions'] }); qc.invalidateQueries({ queryKey: ['accounts'] })
      onClose()
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const setCat = (line: number, category: string | null) => setPreview(preview && { ...preview, rows: preview.rows.map((r) => (r.line === line ? { ...r, category } : r)) })
  return (
    <Modal opened onClose={onClose} title="Импорт выписки CSV / XLSX" size="80rem">
      <Stack>
        <Text size="sm" c="dimmed">Первая строка — заголовки: «Дата», «Сумма» (минус — списание), «Контрагент», «Назначение», «Статья» (необязательно). Дубликаты и ошибки не загружаются.</Text>
        <Group align="end">
          <Select label="Счёт" data={(accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))} value={account} onChange={setAccount} w={260} />
          <FileInput label="Файл" accept=".csv,.xlsx" value={file} onChange={setFile} w={320} placeholder="Выберите файл" />
          <Button onClick={load} loading={busy} disabled={!account || !file}>Проверить</Button>
        </Group>
        {preview && (
          <>
            <Group gap="xs"><Badge color="green">к загрузке: {preview.ok}</Badge><Badge color="gray">дубликаты: {preview.duplicates}</Badge><Badge color="red">ошибки: {preview.errors}</Badge></Group>
            <ScrollArea h={400}>
              <Table>
                <Table.Thead><Table.Tr><Table.Th>Стр.</Table.Th><Table.Th>Дата</Table.Th><Table.Th>Сумма</Table.Th><Table.Th>Контрагент</Table.Th><Table.Th>Назначение</Table.Th><Table.Th>Статья</Table.Th><Table.Th>Статус</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {preview.rows.map((r) => (
                    <Table.Tr key={r.line} c={r.status !== 'ok' ? 'dimmed' : undefined}>
                      <Table.Td>{r.line}</Table.Td><Table.Td>{fmtDate(r.date)}</Table.Td>
                      <Table.Td c={r.direction === 'in' ? 'green' : 'red'}>{r.amount ? signedMoney(r.direction, r.amount) : '—'}</Table.Td>
                      <Table.Td>{r.counterparty}</Table.Td><Table.Td>{r.comment}</Table.Td>
                      <Table.Td w={220}>{r.status === 'ok' && <Select size="xs" value={r.category} onChange={(c) => setCat(r.line, c)} clearable
                        data={(cats.data ?? []).filter((c) => c.direction === r.direction).map((c) => ({ value: c.id, label: c.name }))} />}</Table.Td>
                      <Table.Td>{r.status === 'ok' ? <Badge color="green" size="xs">ок</Badge> : r.status === 'duplicate' ? <Badge color="gray" size="xs">дубликат</Badge> : <Badge color="red" size="xs">{r.errors.join(', ')}</Badge>}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea>
            <Button onClick={confirm} loading={busy} disabled={!preview.ok} w="fit-content">Загрузить {preview.ok} операций</Button>
          </>
        )}
      </Stack>
    </Modal>
  )
}

function Transactions() {
  const { can } = useAuth()
  const accounts = useAccounts()
  const [account, setAccount] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [modal, setModal] = useState<'tx' | 'transfer' | 'import' | null>(null)
  const [storno, setStorno] = useState<Tx | null>(null)
  const [reason, setReason] = useState('')
  const rev = useCommand([['transactions'], ['accounts'], ['planned-payments']], 'Сторно проведено')
  const q = useQuery({ queryKey: ['transactions', account, search], queryFn: () => api<Paginated<Tx>>('/transactions/', { params: { account, search, page_size: 200 } }) })
  return (
    <Stack>
      <SimpleGrid cols={{ base: 2, md: 4 }}>
        {accounts.data?.map((a) => (
          <Card key={a.id} withBorder padding="sm" style={{ cursor: 'pointer', outline: account === a.id ? '2px solid var(--mantine-color-blue-5)' : undefined }}
            onClick={() => setAccount(account === a.id ? null : a.id)}>
            <Text size="sm" c="dimmed">{a.name}</Text><Text fw={700} size="lg">{a.balance === null ? 'скрыто' : money(a.balance)}</Text>
          </Card>
        ))}
      </SimpleGrid>
      <Group>
        <TextInput placeholder="Поиск: контрагент, назначение" value={search} onChange={(e) => setSearch(e.currentTarget.value)} style={{ flex: 1 }} />
        {can('finance.edit') && (
          <>
            <Button leftSection={<IconPlus size={16} />} onClick={() => setModal('tx')}>Операция</Button>
            <Button variant="light" leftSection={<IconArrowsExchange size={16} />} onClick={() => setModal('transfer')}>Перевод</Button>
            <Button variant="light" leftSection={<IconFileImport size={16} />} onClick={() => setModal('import')}>Импорт выписки</Button>
          </>
        )}
      </Group>
      <ScrollArea>
        <Table miw={900}>
          <Table.Thead><Table.Tr><Table.Th>Дата</Table.Th><Table.Th>Счёт</Table.Th><Table.Th>Сумма</Table.Th><Table.Th>Статья</Table.Th><Table.Th>Контрагент</Table.Th><Table.Th>Комментарий</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data?.results.map((t) => (
              <Table.Tr key={t.id} c={t.is_reversed ? 'dimmed' : undefined}>
                <Table.Td>{fmtDate(t.date)}</Table.Td><Table.Td>{t.account_name}</Table.Td>
                <Table.Td c={t.is_transfer ? 'gray' : DIR[t.direction].color} fw={600} style={{ whiteSpace: 'nowrap' }}>{signedMoney(t.direction, t.amount)}</Table.Td>
                <Table.Td>{t.is_transfer ? <Badge variant="light" color="gray">перевод</Badge> : t.category_name ?? <Badge color="orange" variant="light">без статьи</Badge>}
                  {t.reversal_of && <Badge size="xs" color="gray" ml={4}>сторно</Badge>}{t.is_reversed && <Badge size="xs" color="gray" ml={4}>сторнирована</Badge>}</Table.Td>
                <Table.Td>{t.counterparty}{t.order_number && <Text size="xs" c="dimmed">заказ {t.order_number}</Text>}</Table.Td>
                <Table.Td><Text size="sm" lineClamp={2}>{t.comment}</Text></Table.Td>
                <Table.Td>{can('finance.edit') && !t.is_transfer && !t.reversal_of && !t.is_reversed && (
                  <Tooltip label="Сторно"><ActionIcon variant="subtle" onClick={() => setStorno(t)} aria-label="Сторно"><IconArrowBackUp size={16} /></ActionIcon></Tooltip>)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
      {modal === 'tx' && <TxForm onClose={() => setModal(null)} />}
      {modal === 'transfer' && <TransferForm onClose={() => setModal(null)} />}
      {modal === 'import' && <ImportForm onClose={() => setModal(null)} />}
      <Modal opened={!!storno} onClose={() => setStorno(null)} title="Сторно операции">
        <Stack>
          <Text size="sm">Проведённые операции не удаляются. Будет создана встречная операция.</Text>
          <Textarea label="Причина" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Button color="red" disabled={!reason.trim()} onClick={() => rev.mutate({ path: `/transactions/${storno!.id}/reverse/`, body: { reason } }, { onSuccess: () => { setStorno(null); setReason('') } })}>Провести сторно</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

/* ---------- Платёжный календарь ---------- */

function PlannedForm({ p, onClose }: { p?: Planned; onClose: () => void }) {
  const qc = useQueryClient()
  const cats = useCategories()
  const accounts = useAccounts()
  const [v, setV] = useState({
    direction: p?.direction ?? 'out' as 'in' | 'out', amount: p ? Number(p.amount) : '' as number | string, date: p?.date ?? null as string | null,
    category: p?.category ?? null as string | null, account: p?.account ?? null as string | null, counterparty: p?.counterparty ?? '',
    mandatory: p?.mandatory ?? true, confidence: p?.confidence ?? 'confirmed', comment: p?.comment ?? '', reschedule_reason: '',
  })
  const moved = p && v.date !== p.date
  const save = async () => {
    try {
      await api(p ? `/planned-payments/${p.id}/` : '/planned-payments/', { method: p ? 'PATCH' : 'POST', body: { ...v, amount: String(v.amount), ...(p ? { version: p.version } : {}) } })
      qc.invalidateQueries({ queryKey: ['planned-payments'] }); qc.invalidateQueries({ queryKey: ['finance'] })
      onClose()
    } catch (e) { showError(e) }
  }
  return (
    <Modal opened onClose={onClose} title={p ? 'Плановый платёж' : 'Новый плановый платёж'}>
      <Stack>
        <SegmentedControl data={[{ value: 'out', label: 'Выплата' }, { value: 'in', label: 'Поступление' }]} value={v.direction} onChange={(d) => setV({ ...v, direction: d as 'in' | 'out', category: null })} />
        <Group grow>
          <NumberInput label="Сумма, ₽" value={v.amount} thousandSeparator=" " min={0} onChange={(amount) => setV({ ...v, amount })} />
          <DatePickerInput label="Плановая дата" valueFormat="DD.MM.YYYY" value={v.date} onChange={(d) => setV({ ...v, date: toIsoDate(d) })} />
        </Group>
        {moved && <TextInput label="Причина переноса" required value={v.reschedule_reason} onChange={(e) => setV({ ...v, reschedule_reason: e.currentTarget.value })} />}
        <Select label="Статья" data={(cats.data ?? []).filter((c) => c.direction === v.direction).map((c) => ({ value: c.id, label: c.name }))} value={v.category} onChange={(category) => setV({ ...v, category })} />
        <Select label="Счёт" clearable data={(accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))} value={v.account} onChange={(account) => setV({ ...v, account })} />
        <TextInput label="Контрагент" value={v.counterparty} onChange={(e) => setV({ ...v, counterparty: e.currentTarget.value })} />
        <Group>
          <Switch label="Обязательный" checked={v.mandatory} onChange={(e) => setV({ ...v, mandatory: e.currentTarget.checked })} />
          <SegmentedControl size="xs" data={[{ value: 'confirmed', label: 'Подтверждён' }, { value: 'probable', label: 'Вероятный' }]} value={v.confidence} onChange={(confidence) => setV({ ...v, confidence })} />
        </Group>
        <Button onClick={save} disabled={!v.amount || !v.date || (!!moved && !v.reschedule_reason.trim())}>Сохранить</Button>
      </Stack>
    </Modal>
  )
}

function Calendar() {
  const { can } = useAuth()
  const [edit, setEdit] = useState<Planned | null | undefined>(undefined)
  const [pay, setPay] = useState<Planned | null>(null)
  const q = useQuery({ queryKey: ['planned-payments'], queryFn: () => api<Paginated<Planned>>('/planned-payments/', { params: { status__in: 'open,partial', page_size: 500 } }) })
  const rows = q.data?.results ?? []
  const overdue = rows.filter((p) => p.is_overdue)
  const upcoming = rows.filter((p) => !p.is_overdue)
  const table = (list: Planned[]) => (
    <Table highlightOnHover>
      <Table.Thead><Table.Tr><Table.Th>Дата</Table.Th><Table.Th>Сумма</Table.Th><Table.Th>Статья</Table.Th><Table.Th>Контрагент</Table.Th><Table.Th>Статус</Table.Th><Table.Th /></Table.Tr></Table.Thead>
      <Table.Tbody>
        {list.map((p) => (
          <Table.Tr key={p.id} style={{ cursor: 'pointer' }} onClick={() => setEdit(p)}>
            <Table.Td>{fmtDate(p.date)}{p.original_date && <Text size="xs" c="dimmed">перенесён с {fmtDate(p.original_date)}</Text>}</Table.Td>
            <Table.Td c={DIR[p.direction].color} fw={600}>{signedMoney(p.direction, p.remaining)}{Number(p.paid_amount) > 0 && <Text size="xs" c="dimmed">из {money(p.amount)}</Text>}</Table.Td>
            <Table.Td>{p.category_name}</Table.Td>
            <Table.Td>{p.counterparty}{p.order_number && <Text size="xs" c="dimmed">заказ {p.order_number}</Text>}</Table.Td>
            <Table.Td><Group gap={4}><Badge variant="light" color={p.confidence === 'confirmed' ? 'blue' : 'gray'}>{p.confidence === 'confirmed' ? 'подтверждён' : 'вероятный'}</Badge>
              {p.mandatory && p.direction === 'out' && <Badge variant="outline" color="dark" size="xs">обязательный</Badge>}</Group></Table.Td>
            <Table.Td onClick={(e) => e.stopPropagation()}>{can('finance.edit') && <Button size="xs" variant="light" leftSection={<IconCheck size={14} />} onClick={() => setPay(p)}>{p.direction === 'in' ? 'Получено' : 'Оплачено'}</Button>}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
  return (
    <Stack>
      {can('finance.edit') && <Button w="fit-content" leftSection={<IconPlus size={16} />} onClick={() => setEdit(null)}>Плановый платёж</Button>}
      {overdue.length > 0 && (
        <Card withBorder style={{ borderColor: 'var(--mantine-color-red-4)' }}>
          <Text fw={600} c="red" mb="xs">Просрочено: {overdue.length}. Введите новую дату или отметьте оплату.</Text>
          {table(overdue)}
        </Card>
      )}
      <Card withBorder><Text fw={600} mb="xs">Предстоящие</Text>{table(upcoming)}</Card>
      {edit !== undefined && <PlannedForm p={edit ?? undefined} onClose={() => setEdit(undefined)} />}
      {pay && <TxForm planned={pay} onClose={() => setPay(null)} />}
    </Stack>
  )
}

/* ---------- Отчёты ---------- */

interface Cashflow {
  opening: string | null; inflow: string; outflow: string; net: string; closing: string | null
  income: { category: string; amount: string }[]; expense: { category: string; amount: string }[]
  by_month: { month: string; in: string; out: string; net: string }[]; uncategorized: number
}

function CashflowReport() {
  const [period, setPeriod] = useState<[string, string]>([monthStart(), todayIso()])
  const q = useQuery({ queryKey: ['finance', 'cashflow', period], queryFn: () => api<Cashflow>('/finance/cashflow/', { params: { start: period[0], end: period[1] } }) })
  const d = q.data
  return (
    <Stack>
      <Period value={period} onChange={setPeriod} />
      {!d ? <Loader /> : (
        <>
          <Text size="sm" c="dimmed">ДДС — движение денег по датам оплаты. Это не прибыль: авансы, закупки сырья, кредиты и капвложения здесь есть, а в P&L — нет.</Text>
          <SimpleGrid cols={{ base: 2, md: 5 }}>
            <Tile label="Остаток на начало" value={d.opening === null ? 'скрыто' : money(d.opening)} />
            <Tile label="Поступления" value={money(d.inflow)} color="green" />
            <Tile label="Выплаты" value={money(d.outflow)} color="red" />
            <Tile label="Чистый поток" value={money(d.net)} color={Number(d.net) < 0 ? 'red' : undefined} />
            <Tile label="Остаток на конец" value={d.closing === null ? 'скрыто' : money(d.closing)} />
          </SimpleGrid>
          {d.uncategorized > 0 && <Alert color="orange">Есть операции без статьи — разнесите их, чтобы отчёт был точным.</Alert>}
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            {([['Поступления', d.income, 'green'], ['Выплаты', d.expense, 'red']] as const).map(([title, rows, color]) => (
              <Card key={title} withBorder>
                <Text fw={600} mb="xs">{title}</Text>
                <Table>
                  <Table.Tbody>
                    {rows.map((r) => <Table.Tr key={r.category}><Table.Td>{r.category}</Table.Td><Table.Td ta="right" c={color}>{money(r.amount)}</Table.Td></Table.Tr>)}
                  </Table.Tbody>
                </Table>
              </Card>
            ))}
          </SimpleGrid>
          {d.by_month.length > 1 && (
            <Card withBorder>
              <ReactECharts style={{ height: 260 }} option={{
                tooltip: { trigger: 'axis' }, legend: { bottom: 0 }, grid: { left: 70, right: 16, top: 16, bottom: 40 },
                xAxis: { type: 'category', data: d.by_month.map((m) => dayjs(m.month).format('MMM YY')) }, yAxis: { type: 'value' },
                series: [{ name: 'Поступления', type: 'bar', data: d.by_month.map((m) => Number(m.in)), itemStyle: { color: '#40c057' } },
                  { name: 'Выплаты', type: 'bar', data: d.by_month.map((m) => Number(m.out)), itemStyle: { color: '#fa5252' } }],
              }} />
            </Card>
          )}
        </>
      )}
    </Stack>
  )
}

interface Pnl {
  revenue: string; shipped_orders: number; materials: string | null; direct_costs: string; cogs: string | null; gross_profit: string | null
  gross_margin_pct: string | null; opex: string; other_expense: string; other_income: string; tax: string; interest: string
  net_profit: string | null; net_margin_pct: string | null; unknown: string[]; recognition: string
  orders: { order_id: string; number: string; customer: string; area_m2: string; revenue: string; materials: string | null; unknown_reason: string | null; margin: string | null; margin_pct: string | null }[]
}

function PnlReport() {
  const [period, setPeriod] = useState<[string, string]>([monthStart(), todayIso()])
  const q = useQuery({ queryKey: ['finance', 'pnl', period], queryFn: () => api<Pnl>('/finance/pnl/', { params: { start: period[0], end: period[1] } }) })
  const d = q.data
  const unknown = (v: string | null) => (v === null ? <Badge color="gray" variant="light">неизвестно</Badge> : money(v))
  const line = (label: string, v: React.ReactNode, strong = false, minus = false) => (
    <Table.Tr><Table.Td fw={strong ? 700 : undefined} pl={strong ? undefined : 'lg'}>{minus ? '− ' : ''}{label}</Table.Td><Table.Td ta="right" fw={strong ? 700 : undefined}>{v}</Table.Td></Table.Tr>
  )
  return (
    <Stack>
      <Period value={period} onChange={setPeriod} />
      {!d ? <Loader /> : (
        <SimpleGrid cols={{ base: 1, lg: 2 }}>
          <Card withBorder>
            <Text fw={600}>Управленческий P&L</Text>
            <Text size="xs" c="dimmed" mb="xs">Выручка {d.recognition}; авансы не являются выручкой. Закупка сырья попадает в себестоимость через списание.</Text>
            {d.unknown.length > 0 && <Alert color="orange" mb="xs" title="Себестоимость неизвестна">{d.unknown.map((u) => <Text key={u} size="sm">{u}</Text>)}</Alert>}
            <Table>
              <Table.Tbody>
                {line(`Выручка (${d.shipped_orders} отгр.)`, money(d.revenue), true)}
                {line('Сырьё по отгруженным заказам', unknown(d.materials), false, true)}
                {line('Прямые затраты производства', money(d.direct_costs), false, true)}
                {line('Валовая прибыль', <>{unknown(d.gross_profit)} {d.gross_margin_pct && <Text span c="dimmed" size="sm">({d.gross_margin_pct}%)</Text>}</>, true)}
                {line('Операционные расходы', money(d.opex), false, true)}
                {line('Прочие расходы', money(d.other_expense), false, true)}
                {line('Налоги', money(d.tax), false, true)}
                {line('Проценты', money(d.interest), false, true)}
                {line('Прочие доходы', money(d.other_income))}
                {line('Чистая управленческая прибыль', <>{d.net_profit === null ? <Badge color="gray" variant="light">{d.unknown.length ? 'неизвестно' : 'скрыто'}</Badge> : money(d.net_profit)} {d.net_margin_pct && <Text span c="dimmed" size="sm">({d.net_margin_pct}%)</Text>}</>, true)}
              </Table.Tbody>
            </Table>
          </Card>
          <Card withBorder>
            <Text fw={600} mb="xs">Прибыльность заказов</Text>
            <Table>
              <Table.Thead><Table.Tr><Table.Th>Заказ</Table.Th><Table.Th>м²</Table.Th><Table.Th>Выручка</Table.Th><Table.Th>Сырьё</Table.Th><Table.Th>Маржа</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {d.orders.map((o) => (
                  <Table.Tr key={o.order_id}>
                    <Table.Td>{o.number}<Text size="xs" c="dimmed">{o.customer}</Text></Table.Td><Table.Td>{Number(o.area_m2).toFixed(1)}</Table.Td>
                    <Table.Td>{money(o.revenue)}</Table.Td>
                    <Table.Td>{o.materials === null ? <Tooltip label={o.unknown_reason}><Badge color="gray" variant="light">неизвестно</Badge></Tooltip> : money(o.materials)}</Table.Td>
                    <Table.Td>{o.margin === null ? '—' : <>{money(o.margin)} <Text span size="xs" c="dimmed">{o.margin_pct}%</Text></>}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
            {d.orders.length === 0 && <Text c="dimmed" size="sm">За период нет отгруженных заказов.</Text>}
          </Card>
        </SimpleGrid>
      )}
    </Stack>
  )
}

interface PF { category_id: string; category: string; direction: string; plan: string | null; fact: string; deviation: string | null; deviation_pct: string | null }

function PlanFact() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const cats = useCategories()
  const [period, setPeriod] = useState<[string, string]>([monthStart(), todayIso()])
  const [budget, setBudget] = useState<{ category: string | null; amount: number | string } | null>(null)
  const q = useQuery({ queryKey: ['finance', 'plan-fact', period], queryFn: () => api<PF[]>('/finance/plan-fact/', { params: { start: period[0], end: period[1] } }) })
  const saveBudget = async () => {
    try {
      await api('/budgets/', { method: 'POST', body: { month: dayjs(period[0]).startOf('month').format('YYYY-MM-DD'), category: budget!.category, amount: String(budget!.amount) } })
      qc.invalidateQueries({ queryKey: ['finance', 'plan-fact'] }); setBudget(null)
    } catch (e) { showError(e) }
  }
  return (
    <Stack>
      <Group justify="space-between"><Period value={period} onChange={setPeriod} />
        {can('finance.edit') && <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setBudget({ category: null, amount: '' })}>Бюджет на {dayjs(period[0]).format('MMMM')}</Button>}</Group>
      <Table>
        <Table.Thead><Table.Tr><Table.Th>Статья</Table.Th><Table.Th ta="right">План</Table.Th><Table.Th ta="right">Факт</Table.Th><Table.Th ta="right">Отклонение</Table.Th><Table.Th ta="right">%</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data?.map((r) => {
            const bad = r.deviation !== null && (r.direction === 'out' ? Number(r.deviation) > 0 : Number(r.deviation) < 0)
            return (
              <Table.Tr key={r.category_id}>
                <Table.Td>{r.category}</Table.Td><Table.Td ta="right">{r.plan === null ? '—' : money(r.plan)}</Table.Td><Table.Td ta="right">{money(r.fact)}</Table.Td>
                <Table.Td ta="right" c={bad ? 'red' : undefined}>{r.deviation === null ? 'нет плана' : money(r.deviation)}</Table.Td>
                <Table.Td ta="right" c={bad ? 'red' : undefined}>{r.deviation_pct === null ? (r.plan !== null ? 'н/п' : '—') : `${r.deviation_pct}%`}</Table.Td>
              </Table.Tr>
            )
          })}
        </Table.Tbody>
      </Table>
      <Text size="xs" c="dimmed">«н/п» — не применимо: плановая сумма равна нулю.</Text>
      <Modal opened={!!budget} onClose={() => setBudget(null)} title="Бюджет статьи на месяц">
        <Stack>
          <Select label="Статья" data={(cats.data ?? []).map((c) => ({ value: c.id, label: c.name }))} value={budget?.category ?? null} onChange={(category) => setBudget({ ...budget!, category })} searchable />
          <NumberInput label="Сумма, ₽" value={budget?.amount ?? ''} thousandSeparator=" " onChange={(amount) => setBudget({ ...budget!, amount })} />
          <Button onClick={saveBudget} disabled={!budget?.category || budget.amount === ''}>Сохранить</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

/* ---------- Прогноз ---------- */

export function ForecastChart({ f, height = 320 }: { f: Forecast; height?: number }) {
  return (
    <ReactECharts style={{ height }} option={{
      animationDuration: 300,
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => money(v) },
      legend: { bottom: 0 }, grid: { left: 80, right: 16, top: 16, bottom: 48 },
      xAxis: { type: 'category', data: f.days.map((d) => dayjs(d.date).format('DD.MM')) },
      yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${Math.round(v / 1000)} т` } },
      series: [
        { name: 'Остаток (подтверждённое)', type: 'line', step: 'end', data: f.days.map((d) => Number(d.balance)), symbol: 'none', lineStyle: { width: 3 }, itemStyle: { color: '#228be6' },
          markLine: { silent: true, symbol: 'none', data: [{ yAxis: 0, lineStyle: { color: '#fa5252' }, label: { formatter: '0', position: 'insideStartBottom' } }, { yAxis: Number(f.buffer), lineStyle: { color: '#fab005', type: 'dashed' }, label: { formatter: 'буфер', position: 'insideEndTop' } }] } },
        ...(f.scenario === 'optimistic' ? [{ name: 'С вероятными сделками', type: 'line', step: 'end', data: f.days.map((d) => Number(d.balance_with_probable)), symbol: 'none', lineStyle: { type: 'dashed' }, itemStyle: { color: '#82c91e' } }] : []),
      ],
    }} />
  )
}

function ForecastTab() {
  const [horizon, setHorizon] = useState('30')
  const [scenario, setScenario] = useState('base')
  const [delay, setDelay] = useState<number | string>(14)
  const [growth, setGrowth] = useState<number | string>(10)
  const q = useQuery({
    queryKey: ['finance', 'forecast', horizon, scenario, delay, growth],
    queryFn: () => api<Forecast>('/finance/forecast/', { params: { horizon, scenario, ...(scenario === 'pessimistic' ? { income_delay_days: delay, expense_growth_pct: growth } : {}) } }),
  })
  const f = q.data
  return (
    <Stack>
      <Group>
        <SegmentedControl value={horizon} onChange={setHorizon} data={['7', '30', '60', '90'].map((h) => ({ value: h, label: `${h} дн.` }))} />
        <SegmentedControl value={scenario} onChange={setScenario} data={[{ value: 'base', label: 'Базовый' }, { value: 'pessimistic', label: 'Пессимистичный' }, { value: 'optimistic', label: 'Оптимистичный' }]} />
        {scenario === 'pessimistic' && <>
          <NumberInput size="xs" w={170} label="Задержка поступлений, дн." value={delay} onChange={setDelay} min={0} />
          <NumberInput size="xs" w={170} label="Рост выплат, %" value={growth} onChange={setGrowth} min={0} />
        </>}
      </Group>
      {!f ? <Loader /> : (
        <>
          {f.first_gap_date
            ? <Alert color="red" title={`Кассовый разрыв ${fmtDate(f.first_gap_date)}`}>Минимальный остаток {money(f.min_balance)} на {fmtDate(f.min_date)}: не хватает {money(f.max_shortage)}.</Alert>
            : f.buffer_breach_date
              ? <Alert color="yellow" title={`Ниже буфера ${fmtDate(f.buffer_breach_date)}`}>Минимум {money(f.min_balance)} на {fmtDate(f.min_date)} при буфере {money(f.buffer)}.</Alert>
              : <Alert color="green">Разрыва не ожидается. Минимум {money(f.min_balance)} на {fmtDate(f.min_date)}.</Alert>}
          <Card withBorder><ForecastChart f={f} /></Card>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Card withBorder>
              <Text fw={600} mb="xs">Ожидаемые движения</Text>
              <ScrollArea h={300}>
                <Table>
                  <Table.Tbody>
                    {f.items.map((it, i) => (
                      <Table.Tr key={i} c={it.confirmed ? undefined : 'dimmed'}>
                        <Table.Td>{fmtDate(it.date)}</Table.Td><Table.Td>{it.label}{!it.confirmed && <Badge size="xs" ml={4} color="gray">вероятно</Badge>}</Table.Td>
                        <Table.Td ta="right" c={it.direction === 'in' ? 'green' : 'red'}>{signedMoney(it.direction as 'in' | 'out', it.amount)}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>
            <Card withBorder>
              <Text fw={600} mb="xs">Допущения</Text>
              {f.assumptions.map((a) => <Text key={a} size="sm">• {a}</Text>)}
              <Text size="sm" mt="xs">Формула: B(t) = B(t−1) + поступления(t) − выплаты(t). B(0) = {money(f.start_balance)}.</Text>
              {f.overdue_incoming.length > 0 && <>
                <Text fw={600} mt="md" c="orange">Просроченные поступления (не учтены)</Text>
                {f.overdue_incoming.map((o, i) => <Text key={i} size="sm">• {fmtDate(o.date)} {o.label}: {money(o.amount)}</Text>)}
              </>}
            </Card>
          </SimpleGrid>
        </>
      )}
    </Stack>
  )
}

/* ---------- Что если ---------- */

interface Scen { price_per_m2: string | null; area_m2: string | null; revenue: string | null; variable_costs: string | null; fixed_costs: string; profit: string | null; load_pct: string | null; cash_tied: string | null }
interface WhatIf { before: Scen; after: Scen; diff: Record<string, string | null>; assumptions: string[]; unknown: string[]
  base: { source: string; period_days: number; area_m2: string | null; price_per_m2: string | null; material_per_m2: string | null; direct_per_m2: string | null; fixed_per_month: string; capacity_m2_per_month: string | null } }

function WhatIfTab() {
  const [p, setP] = useState({ price_pct: 0, volume_pct: 0, material_pct: 0, fixed_pct: 0, capacity_pct: 0, payment_delay_days: 0 })
  const q = useQuery({ queryKey: ['finance', 'what-if', p], queryFn: () => api<WhatIf>('/finance/what-if/', { method: 'POST', body: p }) })
  const [g, setG] = useState({ price: 6500 as number | string, variable: 2500 as number | string, fixed: 150000 as number | string, target_revenue: 1000000 as number | string, target_profit: 500000 as number | string })
  const goal = useQuery({ queryKey: ['finance', 'goal-plan', g], queryFn: () => api<{ contribution_per_m2: string; revenue_goal?: { area_m2: number | null; revenue: string | null; result: string | null }; profit_goal?: { area_m2: number | null; revenue?: string; result?: string; reason?: string }; assumptions: string[] }>('/finance/goal-plan/', { method: 'POST', body: g }) })
  const slider = (key: keyof typeof p, label: string, min: number, max: number, unit = '%') => (
    <Stack gap={2}>
      <Group justify="space-between"><Text size="sm">{label}</Text><Text size="sm" fw={600}>{p[key] > 0 ? '+' : ''}{p[key]}{unit}</Text></Group>
      <Slider min={min} max={max} step={1} value={p[key]} onChange={(v) => setP({ ...p, [key]: v })} label={null} />
    </Stack>
  )
  const d = q.data
  const row = (label: string, k: keyof Scen, fmt: (v: string | null) => React.ReactNode = money) => (
    <Table.Tr><Table.Td>{label}</Table.Td><Table.Td ta="right">{d ? fmt(d.before[k]) : ''}</Table.Td><Table.Td ta="right">{d ? fmt(d.after[k]) : ''}</Table.Td>
      <Table.Td ta="right" c={d && d.diff[k] && Number(d.diff[k]) !== 0 ? (Number(d.diff[k]) > 0 === (k !== 'variable_costs' && k !== 'fixed_costs' && k !== 'cash_tied') ? 'green' : 'red') : undefined}>
        {d && k in d.diff ? (d.diff[k] === null ? 'неизвестно' : (Number(d.diff[k]) > 0 ? '+' : '') + money(d.diff[k])) : ''}</Table.Td></Table.Tr>
  )
  return (
    <SimpleGrid cols={{ base: 1, lg: 2 }}>
      <Card withBorder>
        <Text fw={600}>«Что если» — месяц</Text>
        <Text size="xs" c="dimmed" mb="sm">Сценарий не меняет цены заказов и рабочий план.</Text>
        <Stack gap="sm">
          {slider('price_pct', 'Цена за м²', -30, 30)}
          {slider('volume_pct', 'Объём продаж', -50, 50)}
          {slider('material_pct', 'Стоимость/расход сырья', -30, 30)}
          {slider('fixed_pct', 'Постоянные затраты', -30, 30)}
          {slider('capacity_pct', 'Мощность цеха', -50, 50)}
          {slider('payment_delay_days', 'Отсрочка оплаты клиентам', 0, 60, ' дн.')}
        </Stack>
        <Table mt="md">
          <Table.Thead><Table.Tr><Table.Th /><Table.Th ta="right">Сейчас</Table.Th><Table.Th ta="right">Сценарий</Table.Th><Table.Th ta="right">Разница</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {row('Цена за м²', 'price_per_m2')}
            {row('Объём, м²', 'area_m2', (v) => (v === null ? '—' : Number(v).toFixed(0)))}
            {row('Выручка', 'revenue')}
            {row('Переменные затраты', 'variable_costs', (v) => (v === null ? 'неизвестно' : money(v)))}
            {row('Постоянные затраты', 'fixed_costs')}
            {row('Прибыль до налогов', 'profit', (v) => (v === null ? <Badge color="gray" variant="light">неизвестно</Badge> : money(v)))}
            {row('Загрузка цеха', 'load_pct', (v) => (v === null ? 'нет данных' : `${v}%`))}
            {row('Деньги в дебиторке', 'cash_tied')}
          </Table.Tbody>
        </Table>
        {d?.unknown.map((u) => <Alert key={u} color="orange" mt="xs" p="xs">{u}</Alert>)}
        {d?.assumptions.map((a) => <Text key={a} size="xs" c="dimmed">• {a}</Text>)}
      </Card>
      <Card withBorder>
        <Text fw={600}>План достижения цели</Text>
        <Text size="xs" c="dimmed" mb="sm">Сколько м² нужно продать для цели по выручке или прибыли.</Text>
        <SimpleGrid cols={2}>
          <NumberInput label="Цена, ₽/м²" value={g.price} thousandSeparator=" " onChange={(price) => setG({ ...g, price })} />
          <NumberInput label="Переменные затраты, ₽/м²" value={g.variable} thousandSeparator=" " onChange={(variable) => setG({ ...g, variable })} />
          <NumberInput label="Постоянные расходы, ₽/мес" value={g.fixed} thousandSeparator=" " onChange={(fixed) => setG({ ...g, fixed })} />
          <div />
          <NumberInput label="Цель по выручке, ₽" value={g.target_revenue} thousandSeparator=" " onChange={(target_revenue) => setG({ ...g, target_revenue })} />
          <NumberInput label="Цель по прибыли до налогов, ₽" value={g.target_profit} thousandSeparator=" " onChange={(target_profit) => setG({ ...g, target_profit })} />
        </SimpleGrid>
        {goal.data && (
          <Stack gap={4} mt="md">
            <KeyValue label="Вклад на м²">{money(goal.data.contribution_per_m2)}</KeyValue>
            {goal.data.revenue_goal && <KeyValue label="Для выручки">{goal.data.revenue_goal.area_m2} м² → результат {money(goal.data.revenue_goal.result)}</KeyValue>}
            {goal.data.profit_goal && (goal.data.profit_goal.area_m2 === null
              ? <Alert color="red" p="xs">{goal.data.profit_goal.reason}</Alert>
              : <KeyValue label="Для прибыли">{goal.data.profit_goal.area_m2} м², выручка {money(goal.data.profit_goal.revenue)}</KeyValue>)}
            {goal.data.assumptions.map((a) => <Text key={a} size="xs" c="dimmed">• {a}</Text>)}
            <Text size="xs" c="dimmed">Чистая прибыль после налогов требует отдельного расчёта. Цифры иллюстративны.</Text>
          </Stack>
        )}
      </Card>
    </SimpleGrid>
  )
}

function Overview() {
  const q = useQuery({ queryKey: ['finance', 'summary'], queryFn: () => api<{ revenue_month: string; gross_profit_month: string | null; net_profit_month: string | null; cash: string | null; forecast_min_balance: string | null; forecast_min_date: string | null; first_gap_date: string | null; overdue_in: string; overdue_out: string; unknown: string[] }>('/finance/summary/') })
  const { can } = useAuth()
  const fc = useQuery({ queryKey: ['finance', 'forecast', '30', 'base'], queryFn: () => api<Forecast>('/finance/forecast/', { params: { horizon: 30 } }), enabled: can('finance.balances') })
  const d = q.data
  if (!d) return <Loader />
  return (
    <Stack>
      <SimpleGrid cols={{ base: 2, md: 3, lg: 6 }}>
        <Tile label="Деньги на счетах" value={d.cash === null ? 'скрыто' : money(d.cash)} />
        <Tile label="Выручка за месяц" value={money(d.revenue_month)} hint="по отгрузке, без НДС" />
        <Tile label="Валовая прибыль" value={d.gross_profit_month === null ? 'неизвестно' : money(d.gross_profit_month)} hint={d.unknown[0]} />
        <Tile label="Чистая прибыль" value={d.net_profit_month === null ? (d.unknown.length ? 'неизвестно' : 'скрыто') : money(d.net_profit_month)} />
        <Tile label="Мин. остаток 30 дн." value={d.forecast_min_balance === null ? 'скрыто' : money(d.forecast_min_balance)} hint={d.forecast_min_date ? `на ${fmtDate(d.forecast_min_date)}` : undefined} color={d.first_gap_date ? 'red' : undefined} />
        <Tile label="Просрочено" value={`+${money(d.overdue_in)}`} hint={`к оплате: ${money(d.overdue_out)}`} color={Number(d.overdue_in) > 0 ? 'orange' : undefined} />
      </SimpleGrid>
      {fc.data && <Card withBorder><Text fw={600}>Прогноз остатка на 30 дней</Text><ForecastChart f={fc.data} height={280} /></Card>}
    </Stack>
  )
}

export function FinancePage() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'overview'
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Финансы</Title>
        <Text size="xs" c="dimmed">Управленческие данные, не заменяют бухгалтерский учёт</Text>
      </Group>
      <Tabs value={tab} onChange={(t) => setParams({ tab: t ?? 'overview' })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="overview">Обзор</Tabs.Tab>
          <Tabs.Tab value="transactions">Операции</Tabs.Tab>
          <Tabs.Tab value="calendar">Платёжный календарь</Tabs.Tab>
          <Tabs.Tab value="cashflow">ДДС</Tabs.Tab>
          <Tabs.Tab value="pnl">P&L</Tabs.Tab>
          <Tabs.Tab value="planfact">План/факт</Tabs.Tab>
          {can('finance.balances') && <Tabs.Tab value="forecast">Прогноз кассы</Tabs.Tab>}
          <Tabs.Tab value="whatif">Что если</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="overview" pt="md"><Overview /></Tabs.Panel>
        <Tabs.Panel value="transactions" pt="md"><Transactions /></Tabs.Panel>
        <Tabs.Panel value="calendar" pt="md"><Calendar /></Tabs.Panel>
        <Tabs.Panel value="cashflow" pt="md"><CashflowReport /></Tabs.Panel>
        <Tabs.Panel value="pnl" pt="md"><PnlReport /></Tabs.Panel>
        <Tabs.Panel value="planfact" pt="md"><PlanFact /></Tabs.Panel>
        <Tabs.Panel value="forecast" pt="md"><ForecastTab /></Tabs.Panel>
        <Tabs.Panel value="whatif" pt="md"><WhatIfTab /></Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
