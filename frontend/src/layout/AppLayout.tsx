import { useState } from 'react'
import { AppShell, Avatar, Badge, Burger, Button, Group, Indicator, Menu, NavLink, ScrollArea, Text, ActionIcon, Tooltip } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import {
  IconBell, IconBuildingFactory2, IconCalendar, IconChartBar, IconChecklist, IconCoin, IconHome, IconLogout,
  IconPlus, IconSettings, IconShoppingCart, IconTarget, IconTimeline, IconTool, IconTruckDelivery, IconBuildingWarehouse,
} from '@tabler/icons-react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { QuickCreateTask } from '../components/QuickCreateTask'

interface Item { to: string; label: string; icon: React.ComponentType<{ size?: number }>; perm?: string; soon?: string }

const ITEMS: Item[] = [
  { to: '/', label: 'Главная', icon: IconHome },
  { to: '/strategy', label: 'Стратегия', icon: IconTarget, perm: 'strategy.view' },
  { to: '/tasks', label: 'Задачи', icon: IconChecklist },
  { to: '/calendar', label: 'Календарь', icon: IconCalendar },
  { to: '/gantt', label: 'Гант', icon: IconTimeline },
  { to: '/sales', label: 'Продажи', icon: IconShoppingCart, perm: 'sales.view' },
  { to: '/production', label: 'Производство', icon: IconBuildingFactory2, perm: 'production.view' },
  { to: '/workshop', label: 'Режим цеха', icon: IconTool, perm: 'production.edit' },
  { to: '/procurement', label: 'Закупки', icon: IconTruckDelivery, perm: 'procurement.view' },
  { to: '/inventory', label: 'Склад', icon: IconBuildingWarehouse, perm: 'inventory.view' },
  { to: '/finance', label: 'Финансы', icon: IconCoin, perm: 'finance.view' },
  { to: '/analytics', label: 'Аналитика', icon: IconChartBar },
  { to: '/notifications', label: 'Уведомления', icon: IconBell },
  { to: '/settings', label: 'Настройки', icon: IconSettings },
]

export function AppLayout() {
  const { me, can, logout } = useAuth()
  const [opened, { toggle, close }] = useDisclosure()
  const [createOpen, setCreateOpen] = useState(false)
  const location = useLocation()
  const unread = useQuery({
    queryKey: ['notifications', 'unread-count'],
    queryFn: () => api<{ count: number }>('/notifications/unread-count/'),
    refetchInterval: 60_000,
  })

  const items = ITEMS.filter((i) => !i.perm || can(i.perm))

  return (
    <AppShell header={{ height: 60 }} navbar={{ width: 240, breakpoint: 'sm', collapsed: { mobile: !opened } }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Меню" />
            <Text fw={800} size="lg">XPS-PLAST</Text>
            <Text c="dimmed" size="sm" visibleFrom="md">{me?.organization?.name}</Text>
          </Group>
          <Group gap="sm" wrap="nowrap">
            <Button leftSection={<IconPlus size={18} />} onClick={() => setCreateOpen(true)} visibleFrom="xs">Создать</Button>
            <ActionIcon size="lg" onClick={() => setCreateOpen(true)} hiddenFrom="xs" aria-label="Создать"><IconPlus size={20} /></ActionIcon>
            <Tooltip label="Уведомления">
              <Indicator label={unread.data?.count} size={18} disabled={!unread.data?.count} color="red">
                <ActionIcon component={Link} to="/notifications" variant="default" size="lg" aria-label="Уведомления">
                  <IconBell size={20} />
                </ActionIcon>
              </Indicator>
            </Tooltip>
            <Menu position="bottom-end">
              <Menu.Target>
                <Avatar color="blue" radius="xl" style={{ cursor: 'pointer' }} aria-label="Профиль">
                  {me?.display_name.slice(0, 1).toUpperCase()}
                </Avatar>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>{me?.display_name}</Menu.Label>
                <Menu.Item disabled>{me?.roles.map((r) => r.name).join(', ') || 'Без роли'}</Menu.Item>
                <Menu.Divider />
                <Menu.Item leftSection={<IconLogout size={16} />} onClick={logout}>Выйти</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        <ScrollArea>
          {items.map((i) => (
            <NavLink
              key={i.to}
              component={Link}
              to={i.to}
              label={i.label}
              leftSection={<i.icon size={20} />}
              rightSection={i.soon ? <Badge size="xs" variant="light" color="gray">{i.soon}</Badge> : undefined}
              active={i.to === '/' ? location.pathname === '/' : location.pathname.startsWith(i.to)}
              onClick={close}
            />
          ))}
        </ScrollArea>
      </AppShell.Navbar>
      <AppShell.Main bg="gray.0">
        <Outlet />
      </AppShell.Main>
      <QuickCreateTask opened={createOpen} onClose={() => setCreateOpen(false)} />
    </AppShell>
  )
}
