export type Priority = 'P1' | 'P2' | 'P3' | 'P4'
export type TaskStatus = 'todo' | 'in_progress' | 'review' | 'done' | 'postponed' | 'cancelled'
export type TaskType = 'strategic' | 'personal' | 'department' | 'cross'

export interface Me {
  id: string
  username: string
  display_name: string
  position: string
  department: string | null
  roles: { code: string; name: string }[]
  permissions: string[]
  organization: { id: string; name: string; timezone: string } | null
  mfa_enabled: boolean
  mfa_setup_required: boolean
  telegram_chat_id: string
}

export interface UserBrief {
  id: string
  username: string
  display_name: string
  position: string
}

export interface Task {
  id: string
  number: number
  title: string
  description: string
  type: TaskType
  parent: string | null
  goal: string | null
  goal_title: string | null
  initiator: string
  initiator_name: string
  assignee: string | null
  assignee_name: string | null
  department: string | null
  priority: Priority
  status: TaskStatus
  planned_start: string | null
  planned_end: string | null
  actual_start: string | null
  actual_end: string | null
  estimate_hours: string | null
  checklist: { text: string; done: boolean }[]
  cancel_reason: string
  is_overdue: boolean
  predecessors: { id: string; lag_days: number }[]
  version: number
  updated_at: string
}

export interface Progress {
  status: 'ok' | 'no_data' | 'achieved' | 'not_achieved'
  percent: string | null
  bar: string | null
  formula: string
  fact: string | null
  fact_date: string | null
}

export interface Goal {
  id: string
  parent: string | null
  level: 'year' | 'quarter' | 'project'
  title: string
  description: string
  owner: string
  owner_name: string
  start_date: string | null
  target_date: string | null
  priority: Priority
  status: 'planned' | 'in_progress' | 'done' | 'on_hold' | 'cancelled'
  kpi_name: string
  unit: string
  direction: 'increase' | 'decrease'
  base_value: string | null
  target_value: string | null
  fact_source: string
  plan_version: number
  progress: Progress
  version: number
}

export interface Notification {
  id: string
  kind: string
  level: 'info' | 'warning' | 'critical'
  title: string
  body: string
  entity_type: string
  entity_id: string | null
  read_at: string | null
  created_at: string
}

export interface Tile {
  key: string
  title: string
  status: string
  value: string | null
  hint: string
  level: 'ok' | 'info' | 'warning' | 'critical'
  link: string
}

export interface Dashboard {
  date: string
  calculated_at: string
  my_tasks: { overdue: Task[]; today: Task[]; upcoming: Task[]; done_today: number }
  tiles: Tile[]
  goals: Goal[] | null
  partner_tasks: { user: { id: string; name: string }; open: number; overdue: number }[] | null
}
