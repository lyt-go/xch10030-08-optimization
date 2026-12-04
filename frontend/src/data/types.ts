/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 登记表单实际必填字段；缺省时沿用前三个字段 */
  formRequiredFields?: string[]
  /** 系统自动生成/流转维护的字段，登记表单中只读展示 */
  autoFields?: string[]
  /** 动作需要在确认框里补充文字（如移交经办人） */
  promptAction?: string
  /** 三个统计卡片对应的状态；首卡固定为总数，null 表示沿用通用规则 */
  statStatuses?: (string | null)[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
