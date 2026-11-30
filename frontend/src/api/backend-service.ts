import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, HandoverForm, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

/** 批量送检：同一交接编号重投返回原受理单，不会增发。 */
export async function submitHandover(
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request('/api/handover_form/handover', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  if (!response.ok) throw new Error('送检受理单提交失败')
  return await response.json()
}

/** 断线后按交接编号回查实际受理结果和已保存的收样范围。 */
export async function lookupHandover(handoverNo: string): Promise<ActionResult> {
  const response = await request(
    `/api/handover_form/handover/${encodeURIComponent(handoverNo)}`,
  )
  if (!response.ok) throw new Error('受理单回查失败')
  return await response.json()
}

export function asHandover(entry: EntryRow | HandoverForm | null | undefined): HandoverForm | null {
  return (entry as HandoverForm | null | undefined) ?? null
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
