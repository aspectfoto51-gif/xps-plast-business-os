import { Center, Loader } from '@mantine/core'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import { AppLayout } from './layout/AppLayout'
import { CalendarPage } from './pages/CalendarPage'
import { GanttPage } from './pages/GanttPage'
import { ComingSoonPage } from './pages/ComingSoonPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NotificationsPage } from './pages/NotificationsPage'
import { StrategyPage } from './pages/StrategyPage'
import { TasksPage } from './pages/TasksPage'

const SOON = ['sales', 'production', 'workshop', 'procurement', 'inventory', 'finance', 'analytics', 'settings']

export default function App() {
  const { me, loading, can } = useAuth()
  if (loading) return <Center h="100vh"><Loader /></Center>
  if (!me) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  }
  return (
    <Routes>
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />
        {can('strategy.view') && <Route path="/strategy" element={<StrategyPage />} />}
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/gantt" element={<GanttPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        {SOON.map((s) => <Route key={s} path={`/${s}`} element={<ComingSoonPage section={s} />} />)}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
