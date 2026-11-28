"""图录缺证办理与付印回执接口。

固定路径必须声明在 ``/api/catalogue/{publication_id}`` 之前，避免被动态段吃掉。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import catalogue

router = APIRouter(prefix="/api/catalogue", tags=["图录缺证办理"])


class PagePayload(BaseModel):
    page_no: str
    work_id: int | None = None
    认证ID: int | None = None


class CataloguePayload(BaseModel):
    出版物名称: str
    出版日期: str = ""
    编著者: str = ""
    出版社: str = ""
    pages: list[PagePayload] = Field(default_factory=list)


class ReviewPayload(BaseModel):
    actor: str = "编辑"


class IssuanceBasisPayload(BaseModel):
    authentication_id: int
    receipt_no: str
    actor: str = "补证员"


class ReceiptPayload(BaseModel):
    page_nos: list[str] = Field(default_factory=list)
    actor: str = "编辑"
    labels: dict[str, str] = Field(default_factory=dict)
    note: str = ""
    purpose: str = "付印"


class VerifyPayload(BaseModel):
    actual_pages: list[str] = Field(default_factory=list)
    claimed_labels: dict[str, str] = Field(default_factory=dict)
    operator: str = "印务"


@router.get("")
def list_catalogues() -> dict[str, Any]:
    """列出全部图录及其缺证、回执与补印状态。"""
    items = catalogue.list_catalogues()
    return {"items": items, "total": len(items)}


@router.get("/tasks")
def pending_tasks() -> dict[str, Any]:
    """图录待办：缺证送审、县展印样请求、末件签发依据等。"""
    items = catalogue.pending_tasks()
    return {"items": items, "total": len(items)}


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    """按回执号核对已留档版面；返回的是当次交稿快照。"""
    receipt = catalogue.get_receipt(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"付印回执 {receipt_no} 不存在")
    return receipt


@router.post("/receipts/{receipt_no}/verify")
def verify_receipt(receipt_no: str, payload: VerifyPayload) -> dict[str, Any]:
    """印务核对实际收到的版面：缩编/齐页/超页、冒用证书与是否补印。"""
    result = catalogue.verify_receipt(
        receipt_no,
        payload.actual_pages,
        payload.claimed_labels,
        operator=payload.operator,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "回执核对失败"))
    return result


@router.post("")
def create_catalogue(payload: CataloguePayload) -> dict[str, Any]:
    """登记图录出版物：书名、出版日期和图录版面。"""
    pages = [
        {
            "版面号": page.page_no,
            "作品ID": page.work_id,
            "认证ID": page.认证ID,
        }
        for page in payload.pages
    ]
    result = catalogue.create_catalogue(
        payload.出版物名称,
        payload.出版日期,
        pages,
        editor=payload.编著者,
        publisher=payload.出版社,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "图录登记失败"))
    return result


@router.get("/{publication_id}")
def get_catalogue(publication_id: int) -> dict[str, Any]:
    summary = catalogue.catalogue_summary(publication_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"图录 {publication_id} 不存在")
    return summary


@router.post("/{publication_id}/review")
def submit_review(publication_id: int, payload: ReviewPayload | None = None) -> dict[str, Any]:
    """缺证图录送审入口：编者不必等证书齐全。"""
    result = catalogue.submit_review(publication_id, (payload or ReviewPayload()).actor)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "送审失败"))
    return result


@router.post("/{publication_id}/issuance-basis")
def file_issuance_basis(publication_id: int, payload: IssuanceBasisPayload) -> dict[str, Any]:
    """补证员递交末件签发依据，形成待办，等待签发认证。"""
    result = catalogue.file_issuance_basis(
        publication_id, payload.authentication_id, payload.receipt_no, payload.actor
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "递交失败"))
    return result


@router.post("/{publication_id}/receipts")
def create_receipt(publication_id: int, payload: ReceiptPayload) -> dict[str, Any]:
    """登记付印/印样回执，只覆盖回执里实际列出的版面。"""
    result = catalogue.create_print_receipt(
        publication_id,
        payload.page_nos,
        actor=payload.actor,
        labels=payload.labels,
        note=payload.note,
        purpose=payload.purpose,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "回执登记失败"))
    return result


@router.post("/{publication_id}/pages")
def add_page(publication_id: int, payload: PagePayload) -> dict[str, Any]:
    """补证后新增版面；旧回执不覆盖新页。"""
    result = catalogue.add_catalogue_page(
        publication_id, payload.page_no, payload.work_id, payload.认证ID
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "新增版面失败"))
    return result


@router.get("/{publication_id}/reprint-status")
def reprint_status(publication_id: int) -> dict[str, Any]:
    """按各次回执的最近核对结果判断是否还要补印。"""
    result = catalogue.reprint_status(publication_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"图录 {publication_id} 不存在")
    return result
