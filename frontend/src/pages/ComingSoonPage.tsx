import { Card, Stack, Text, Title } from '@mantine/core'

const INFO: Record<string, { title: string; stage: string; text: string }> = {
  calendar: { title: 'Календарь', stage: 'этап 1', text: 'Задачи по дням, неделям и месяцам с перетаскиванием.' },
  gantt: { title: 'Гант', stage: 'этап 1', text: 'Плановые и фактические полосы, связи задач, линия «сегодня».' },
  sales: { title: 'Продажи', stage: 'этап 2', text: 'Клиенты, сделки, заказы и передача в производство.' },
  production: { title: 'Производство', stage: 'этап 2', text: 'Производственные задания, загрузка цеха, дефицит сырья.' },
  workshop: { title: 'Режим цеха', stage: 'этап 2', text: 'Экран для планшета: задания смены и кнопки «Начать», «Завершить», «Брак».' },
  procurement: { title: 'Закупки', stage: 'этап 2', text: 'Потребности, поставщики, закупочные заказы и приход.' },
  inventory: { title: 'Склад', stage: 'этап 2', text: 'Остатки, резервы, движения и прогноз дефицита.' },
  finance: { title: 'Финансы', stage: 'этап 3', text: 'ДДС, P&L, платёжный календарь и прогноз кассового разрыва.' },
  analytics: { title: 'Аналитика', stage: 'этап 3', text: 'Графики план/факт по продажам, производству и финансам.' },
  settings: { title: 'Настройки', stage: 'этап 1', text: 'Пока справочники, роли и сотрудники настраиваются в административной панели.' },
}

export function ComingSoonPage({ section }: { section: string }) {
  const info = INFO[section]
  return (
    <Stack>
      <Title order={2}>{info.title}</Title>
      <Card withBorder>
        <Text fw={600}>Раздел в разработке ({info.stage})</Text>
        <Text c="dimmed" mt="xs">{info.text}</Text>
        {section === 'settings' && <Text mt="sm"><a href="/admin/">Открыть административную панель</a></Text>}
      </Card>
    </Stack>
  )
}
