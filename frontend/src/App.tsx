import { Center, Loader } from '@mantine/core'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth/AuthContext'
import { AppLayout } from './layout/AppLayout'
import { CalendarPage } from './pages/CalendarPage'
import { GanttPage } from './pages/GanttPage'
import { HomePage } from './pages/HomePage'
import { InvitePage, ResetPasswordPage } from './pages/InvitePage'
import { ForgotPasswordPage, LoginPage } from './pages/LoginPage'
import { MfaSetupPage } from './pages/MfaSetupPage'
import { SettingsPage } from './pages/SettingsPage'
import { NotificationsPage } from './pages/NotificationsPage'
import { StrategyPage } from './pages/StrategyPage'
import { TasksPage } from './pages/TasksPage'
import { SalesPage } from './pages/SalesPage'
import { ProductionPage } from './pages/ProductionPage'
import { WorkshopPage } from './pages/WorkshopPage'
import { InventoryPage } from './pages/InventoryPage'
import { ProcurementPage } from './pages/ProcurementPage'
import { FinancePage } from './pages/FinancePage'
import { AnalyticsPage } from './pages/AnalyticsPage'


export default function App() {
  const { me, loading, can } = useAuth()
  if (loading) return <Center h="100vh"><Loader /></Center>
  const publicRoutes = (
    <>
      <Route path="/invite/:token" element={<InvitePage />} />
      <Route path="/reset-password/:uid/:token" element={<ResetPasswordPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
    </>
  )
  if (!me) {
    return (
      <Routes>
        {publicRoutes}
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  }
  if (me.mfa_setup_required) return <MfaSetupPage />
  return (
    <Routes>
      {publicRoutes}
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />
        {can('strategy.view') && <Route path="/strategy" element={<StrategyPage />} />}
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/gantt" element={<GanttPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        {can('sales.view') && <Route path="/sales" element={<SalesPage />} />}
        {can('production.view') && <Route path="/production" element={<ProductionPage />} />}
        {can('production.edit') && <Route path="/workshop" element={<WorkshopPage />} />}
        {can('inventory.view') && <Route path="/inventory" element={<InventoryPage />} />}
        {can('procurement.view') && <Route path="/procurement" element={<ProcurementPage />} />}
        {can('finance.view') && <Route path="/finance" element={<FinancePage />} />}
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
