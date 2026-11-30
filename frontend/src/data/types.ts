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
  required?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type SampleItem = {
  样品编号: string
  所属项目: string
  土样ID: number | null
  状态: string
  可接收: string
  说明: string
  建议?: string
  所在受理单?: string
  所在受理单状态?: string
  签收日期?: string
}

export type HandoverForm = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  交接编号: string
  所属项目: string
  送检人: string
  送检日期: string
  样品编号: string
  样品数量: number
  受理人: string
  受理日期: string
  受理结果: string
  备注说明: string
  样品明细: SampleItem[]
  本次收样范围: string[]
  已受理样品?: string[]
  冲突样品: string[]
  未交付样品: string[]
  待下次交接: string[]
  待下次交接原因?: { 样品编号: string; 原因: string }[]
  已在其他受理单?: {
    样品编号: string
    所属项目: string
    所在受理单: string
    受理单状态: string
    说明: string
  }[]
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: HandoverForm | EntryRow | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
