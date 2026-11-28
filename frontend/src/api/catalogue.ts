/** 图录缺证办理接口封装。 */
import { fetchJson, request } from './client'
import type {
  CatalogueSummary,
  CatalogueTask,
  PrintReceipt,
  ReprintStatus,
  Verification,
} from '@/data/catalogue'

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok || payload?.ok === false) {
    throw new Error(payload?.detail || payload?.message || `接口返回 ${response.status}`)
  }
  return payload as T
}

export async function listCatalogues(): Promise<CatalogueSummary[]> {
  const data = await fetchJson<{ items: CatalogueSummary[]; total: number }>(
    '/api/catalogue',
  )
  return data.items
}

export async function loadCatalogue(publicationId: number): Promise<CatalogueSummary> {
  return await fetchJson<CatalogueSummary>(`/api/catalogue/${publicationId}`)
}

export async function loadPendingTasks(): Promise<CatalogueTask[]> {
  const data = await fetchJson<{ items: CatalogueTask[]; total: number }>(
    '/api/catalogue/tasks',
  )
  return data.items
}

export async function submitCatalogueReview(
  publicationId: number,
  actor = '编辑',
): Promise<{ ok: boolean; message: string }> {
  return await postJson(`/api/catalogue/${publicationId}/review`, { actor })
}

export async function fileIssuanceBasis(
  publicationId: number,
  authenticationId: number,
  receiptNo: string,
  actor = '补证员',
): Promise<{ ok: boolean; message: string }> {
  return await postJson(`/api/catalogue/${publicationId}/issuance-basis`, {
    authentication_id: authenticationId,
    receipt_no: receiptNo,
    actor,
  })
}

export async function createPrintReceipt(
  publicationId: number,
  pageNos: string[],
  options: { labels?: Record<string, string>; purpose?: string; note?: string; actor?: string } = {},
): Promise<{ ok: boolean; message: string; receipt: PrintReceipt }> {
  return await postJson(`/api/catalogue/${publicationId}/receipts`, {
    page_nos: pageNos,
    labels: options.labels ?? {},
    purpose: options.purpose ?? '付印',
    note: options.note ?? '',
    actor: options.actor ?? '编辑',
  })
}

export async function getPrintReceipt(receiptNo: string): Promise<PrintReceipt> {
  return await fetchJson<PrintReceipt>(`/api/catalogue/receipts/${receiptNo}`)
}

export async function verifyPrintReceipt(
  receiptNo: string,
  actualPages: string[],
  claimedLabels: Record<string, string> = {},
  operator = '印务',
): Promise<Verification> {
  return await postJson(`/api/catalogue/receipts/${receiptNo}/verify`, {
    actual_pages: actualPages,
    claimed_labels: claimedLabels,
    operator,
  })
}

export async function addCataloguePage(
  publicationId: number,
  pageNo: string,
  workId?: number,
  authenticationId?: number,
): Promise<{ ok: boolean; message: string }> {
  return await postJson(`/api/catalogue/${publicationId}/pages`, {
    page_no: pageNo,
    work_id: workId ?? null,
    认证ID: authenticationId ?? null,
  })
}

export async function loadReprintStatus(publicationId: number): Promise<ReprintStatus> {
  return await fetchJson<ReprintStatus>(`/api/catalogue/${publicationId}/reprint-status`)
}

export async function issueAuthentication(
  authenticationId: number,
): Promise<{ ok: boolean; message: string }> {
  const data = await postJson<{ ok: boolean; message: string }>(
    `/api/authentication/${authenticationId}/actions`,
    { action: '签发认证' },
  )
  return data
}
