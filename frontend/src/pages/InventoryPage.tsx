import { useState } from 'react'
import { Alert, Badge, Button, Group, Loader, Modal, NumberInput, ScrollArea, Select, Stack, Table, Tabs, Text, Textarea, TextInput, Title, Tooltip } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconArrowBackUp, IconMinus, IconPlus, IconAdjustments, IconSearch } from '@tabler/icons-react'
import { api, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { type Balance, type Material, qty, useCommand } from '../features/common'
import { fmtDate, fmtDateTime } from '../lib/format'
import { EmptyDictHint, QuickAdd } from '../features/Dictionaries'

interface Movement {
  id: string; material: string; material_name: string; kind: string; kind_label: string; delta: string; status: string
  posted_at: string | null; comment: string; reversal_of: string | null; author: string | null; created_at: string
}

const KIND_FORM: Record<string, { title: string; hint: string }> = {
  receipt: { title: 'Приход без закупки', hint: 'Для прихода по заказу поставщику используйте «Закупки → Принять».' },
  issue: { title: 'Выдача в производство', hint: 'Обычно сырьё списывается автоматически при завершении задания.' },
  scrap: { title: 'Списание / брак сырья', hint: 'Укажите причину списания.' },
  return: { title: 'Возврат на склад', hint: '' },
  adjustment: { title: 'Корректировка по инвентаризации', hint: 'Введите отклонение: плюс — излишек, минус — недостача.' },
}

export const useMaterials = () =>
  useQuery({ queryKey: ['materials'], queryFn: () => api<Paginated<Material>>('/materials/', { params: { page_size: 500 } }) })

function MovementForm({ kind, material, onClose }: { kind: string; material?: string; onClose: () => void }) {
  const materials = useMaterials()
  const cmd = useCommand([['stock-balances'], ['stock-movements']], 'Движение проведено')
  const [m, setM] = useState<string | null>(material ?? null)
  const [q, setQ] = useState<number | string>('')
  const [comment, setComment] = useState('')
  const f = KIND_FORM[kind]
  const needReason = kind === 'scrap' || kind === 'adjustment'
  return (
    <Modal opened onClose={onClose} title={f.title}>
      <Stack>
        {f.hint && <Text size="sm" c="dimmed">{f.hint}</Text>}
        <Group gap="xs" align="end" wrap="nowrap">
          <Select label="Материал" searchable value={m} onChange={setM} style={{ flex: 1 }} nothingFoundMessage="Нет материалов"
            data={(materials.data?.results ?? []).map((x) => ({ value: x.id, label: `${x.name} (${x.unit_label})` }))} />
          <QuickAdd dictKey="materials" onCreated={(r) => setM(r.id)} />
        </Group>
        <EmptyDictHint dictKey="materials" show={!!materials.data && materials.data.results.length === 0} />
        <NumberInput label={kind === 'adjustment' ? 'Отклонение' : 'Количество'} value={q} onChange={setQ} decimalScale={4}
          allowNegative={kind === 'adjustment'} />
        <Textarea label={needReason ? 'Причина' : 'Комментарий'} required={needReason} value={comment} onChange={(e) => setComment(e.currentTarget.value)} />
        <Button loading={cmd.isPending} disabled={!m || q === '' || Number(q) === 0 || (needReason && !comment.trim())}
          onClick={() => cmd.mutate({ path: '/stock-movements/', body: { material: m, kind, quantity: String(q), comment } }, { onSuccess: onClose })}>
          Провести
        </Button>
      </Stack>
    </Modal>
  )
}

function Balances({ onPick }: { onPick: (id: string) => void }) {
  const [search, setSearch] = useState('')
  const q = useQuery({ queryKey: ['stock-balances'], queryFn: () => api<Balance[]>('/stock/balances/') })
  if (!q.data) return <Loader />
  const rows = q.data.filter((r) => !search || (r.name + r.sku).toLowerCase().includes(search.toLowerCase()))
  return (
    <Stack>
      <TextInput leftSection={<IconSearch size={16} />} placeholder="Поиск материала" value={search} onChange={(e) => setSearch(e.currentTarget.value)} />
      <ScrollArea>
        <Table highlightOnHover miw={900}>
          <Table.Thead><Table.Tr><Table.Th>Материал</Table.Th><Table.Th>На складе</Table.Th><Table.Th>В резерве</Table.Th>
            <Table.Th>Доступно</Table.Th><Table.Th>Ожидается</Table.Th><Table.Th>Минимум</Table.Th><Table.Th>Прогноз</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.material_id} style={{ cursor: 'pointer' }} onClick={() => onPick(r.material_id)}>
                <Table.Td><Text fw={600} size="sm">{r.name}</Text><Text size="xs" c="dimmed">{r.sku}</Text></Table.Td>
                <Table.Td>{qty(r.on_hand, r.unit)}</Table.Td>
                <Table.Td>{qty(r.reserved)}</Table.Td>
                <Table.Td c={Number(r.available) < 0 ? 'red' : Number(r.available) < Number(r.min_stock) ? 'orange' : undefined} fw={600}>{qty(r.available)}</Table.Td>
                <Table.Td>{Number(r.expected) > 0 ? qty(r.expected) : '—'}
                  {r.overdue_receipts.length > 0 && <Tooltip label="Есть просроченная поставка — в прогнозе не учитывается"><Badge color="red" size="xs" ml={4}>просрочка</Badge></Tooltip>}</Table.Td>
                <Table.Td>{qty(r.min_stock)}</Table.Td>
                <Table.Td>{r.shortage_date
                  ? <Badge color={r.order_overdue ? 'red' : 'orange'}>ниже минимума {fmtDate(r.shortage_date)}</Badge>
                  : <Badge color="green" variant="light">запаса хватает</Badge>}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
      <Text size="xs" c="dimmed">Доступно = на складе − резерв под принятые задания. Прогноз = остаток + подтверждённые поставки − плановый расход по заданиям.</Text>
    </Stack>
  )
}

function Journal({ material, setMaterial }: { material: string | null; setMaterial: (m: string | null) => void }) {
  const { can } = useAuth()
  const materials = useMaterials()
  const [storno, setStorno] = useState<Movement | null>(null)
  const [reason, setReason] = useState('')
  const cmd = useCommand([['stock-balances'], ['stock-movements']], 'Сторно проведено')
  const q = useQuery({
    queryKey: ['stock-movements', material],
    queryFn: () => api<Paginated<Movement>>('/stock-movements/', { params: { material, page_size: 200 } }),
  })
  const reversed = new Set(q.data?.results.map((m) => m.reversal_of).filter(Boolean))
  return (
    <Stack>
      <Select placeholder="Все материалы" clearable searchable value={material} onChange={setMaterial} w={360}
        data={(materials.data?.results ?? []).map((x) => ({ value: x.id, label: x.name }))} />
      <ScrollArea>
        <Table miw={820}>
          <Table.Thead><Table.Tr><Table.Th>Когда</Table.Th><Table.Th>Материал</Table.Th><Table.Th>Операция</Table.Th>
            <Table.Th>Изменение</Table.Th><Table.Th>Комментарий</Table.Th><Table.Th>Кто</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data?.results.map((m) => (
              <Table.Tr key={m.id} c={reversed.has(m.id) ? 'dimmed' : undefined}>
                <Table.Td>{fmtDateTime(m.posted_at ?? m.created_at)}</Table.Td><Table.Td>{m.material_name}</Table.Td>
                <Table.Td>{m.kind_label}{reversed.has(m.id) && <Badge size="xs" color="gray" ml={4}>сторнировано</Badge>}</Table.Td>
                <Table.Td c={Number(m.delta) < 0 ? 'red' : 'green'} fw={600}>{Number(m.delta) > 0 ? '+' : ''}{qty(m.delta)}</Table.Td>
                <Table.Td>{m.comment}</Table.Td><Table.Td>{m.author ?? 'система'}</Table.Td>
                <Table.Td>{can('inventory.edit') && m.kind !== 'reversal' && !reversed.has(m.id) && (
                  <Tooltip label="Отменить проводку встречным движением"><Button size="xs" variant="subtle" leftSection={<IconArrowBackUp size={14} />} onClick={() => setStorno(m)}>Сторно</Button></Tooltip>
                )}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
      <Modal opened={!!storno} onClose={() => setStorno(null)} title="Сторно проводки">
        <Stack>
          <Alert color="gray">Проведённые движения не удаляются. Будет создано встречное движение на {storno && qty(-Number(storno.delta))}.</Alert>
          <Textarea label="Причина" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Button color="red" disabled={!reason.trim()} loading={cmd.isPending}
            onClick={() => cmd.mutate({ path: `/stock-movements/${storno!.id}/reverse/`, body: { comment: reason } }, { onSuccess: () => { setStorno(null); setReason('') } })}>Провести сторно</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

export function InventoryPage() {
  const { can } = useAuth()
  const [tab, setTab] = useState<string | null>('balances')
  const [kind, setKind] = useState<string | null>(null)
  const [material, setMaterial] = useState<string | null>(null)
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Склад</Title>
        {can('inventory.edit') && (
          <Group gap="xs">
            <Button leftSection={<IconPlus size={16} />} onClick={() => setKind('receipt')}>Приход</Button>
            <Button variant="light" leftSection={<IconMinus size={16} />} onClick={() => setKind('issue')}>Выдача</Button>
            <Button variant="light" color="red" onClick={() => setKind('scrap')}>Списание</Button>
            <Button variant="light" color="gray" leftSection={<IconAdjustments size={16} />} onClick={() => setKind('adjustment')}>Инвентаризация</Button>
          </Group>
        )}
      </Group>
      <Tabs value={tab} onChange={setTab}>
        <Tabs.List><Tabs.Tab value="balances">Остатки</Tabs.Tab><Tabs.Tab value="journal">Журнал движений</Tabs.Tab></Tabs.List>
        <Tabs.Panel value="balances" pt="md"><Balances onPick={(id) => { setMaterial(id); setTab('journal') }} /></Tabs.Panel>
        <Tabs.Panel value="journal" pt="md"><Journal material={material} setMaterial={setMaterial} /></Tabs.Panel>
      </Tabs>
      {kind && <MovementForm kind={kind} material={material ?? undefined} onClose={() => setKind(null)} />}
    </Stack>
  )
}
