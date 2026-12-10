import { useState } from 'react'
import { Alert, Anchor, Badge, Button, Card, FileInput, Group, ScrollArea, Stack, Table, Text, ThemeIcon } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconCheck, IconDownload, IconFileSpreadsheet } from '@tabler/icons-react'
import { api, upload } from '../api/client'
import { showError } from './common'

type Kind = { code: string; title: string; description: string; columns: { title: string; required: boolean; hint: string; example: string }[] }
type Row = { line: number; status: 'ok' | 'duplicate' | 'error'; errors: string[]; data: Record<string, string | null> }
type Preview = { columns: { key: string; title: string }[]; rows: Row[]; ok: number; duplicates: number; errors: number }

const STATUS = { ok: { color: 'green', label: 'к загрузке' }, duplicate: { color: 'gray', label: 'уже есть' }, error: { color: 'red', label: 'ошибка' } } as const

function KindCard({ kind, step }: { kind: Kind; step: number }) {
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<number | null>(null)
  const form = () => { const fd = new FormData(); fd.append('file', file!); return fd }
  const check = async () => {
    setBusy(true); setDone(null)
    try { setPreview(await upload<Preview>(`/data-import/${kind.code}/preview/`, form())) } catch (e) { showError(e); setPreview(null) } finally { setBusy(false) }
  }
  const confirm = async () => {
    setBusy(true)
    try {
      const r = await upload<{ created: number }>(`/data-import/${kind.code}/confirm/`, form())
      setDone(r.created); setPreview(null); setFile(null)
      notifications.show({ color: 'green', message: `${kind.title}: загружено ${r.created}` })
      qc.invalidateQueries()
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const shown = preview?.columns.slice(0, 5) ?? []
  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group justify="space-between" align="start" wrap="nowrap">
          <Group gap="sm" align="start" wrap="nowrap" style={{ flex: 1, minWidth: 0 }}>
            <ThemeIcon variant="light" radius="xl" size="lg">{done !== null ? <IconCheck size={18} /> : step}</ThemeIcon>
            <div>
              <Text fw={700}>{kind.title}</Text>
              <Text size="sm" c="dimmed">{kind.description}</Text>
              <Text size="xs" c="dimmed" mt={4}>
                Колонки: {kind.columns.map((c) => c.title + (c.required ? '*' : '') + (c.hint ? ` (${c.hint})` : '')).join(', ')}
              </Text>
            </div>
          </Group>
          <Anchor href={`/api/v1/data-import/${kind.code}/template/`} size="sm" style={{ whiteSpace: 'nowrap' }}>
            <Group gap={4}><IconDownload size={16} />Шаблон XLSX</Group>
          </Anchor>
        </Group>
        <Group align="end">
          <FileInput leftSection={<IconFileSpreadsheet size={16} />} placeholder="Файл CSV или XLSX" accept=".csv,.xlsx" value={file}
            onChange={(f) => { setFile(f); setPreview(null) }} w={320} clearable />
          <Button variant="light" onClick={check} loading={busy && !preview} disabled={!file}>Проверить</Button>
          {preview && <Button onClick={confirm} loading={busy} disabled={!preview.ok}>Загрузить {preview.ok}</Button>}
        </Group>
        {done !== null && <Alert color="green" py="xs">Загружено записей: {done}.</Alert>}
        {preview && (
          <>
            <Group gap="xs">
              <Badge color="green">к загрузке: {preview.ok}</Badge>
              <Badge color="gray">уже есть: {preview.duplicates}</Badge>
              <Badge color="red">ошибки: {preview.errors}</Badge>
              <Text size="xs" c="dimmed">Строки с ошибками и дубли не загружаются. Исправьте файл и проверьте снова.</Text>
            </Group>
            <ScrollArea.Autosize mah={360}>
              <Table striped fz="sm">
                <Table.Thead><Table.Tr><Table.Th>Стр.</Table.Th>{shown.map((c) => <Table.Th key={c.key}>{c.title}</Table.Th>)}<Table.Th>Статус</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {preview.rows.map((r) => (
                    <Table.Tr key={r.line}>
                      <Table.Td>{r.line}</Table.Td>
                      {shown.map((c) => <Table.Td key={c.key}>{r.data[c.key] ?? '—'}</Table.Td>)}
                      <Table.Td>
                        <Badge color={STATUS[r.status].color} variant="light">{STATUS[r.status].label}</Badge>
                        {r.errors.length > 0 && <Text size="xs" c={r.status === 'error' ? 'red' : 'dimmed'}>{r.errors.join('; ')}</Text>}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea.Autosize>
          </>
        )}
      </Stack>
    </Card>
  )
}

export function DataImportPanel() {
  const kinds = useQuery({ queryKey: ['data-import'], queryFn: () => api<Kind[]>('/data-import/') })
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Перенос данных из прежнего учёта. Загружайте по порядку: поставщики, затем материалы с остатками, клиенты, счета и открытые долги.
        Сначала файл проверяется — ничего не сохраняется, пока вы не нажмёте «Загрузить». Повторная загрузка того же файла не создаёт дублей.
      </Text>
      {(kinds.data ?? []).map((k, i) => <KindCard key={k.code} kind={k} step={i + 1} />)}
    </Stack>
  )
}
