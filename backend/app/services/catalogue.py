"""图录缺证办理与付印回执领域服务。

业务链路：

1. 出版成果中的图录（如县馆小册）登记书名与出版日期，并挂一份「图录版面」清单；
2. 版面逐件对应作品与作品认证，认证未签发的版面记为缺证，图录带缺证异常；
3. 编者通过「缺证图录送审」入口把缺证图录送审，不必等所有证书齐全；
4. 作品认证依据「封样取用回执」绑定需要签发的实物，补证后版面转为已证实版面；
5. 编者登记付印回执，把回执里实际列出的版面交付印务；未签发的作品只能以
   「待核」标签出现在付印版面，不能冒用「已认证」；
6. 印务按回执核对实际收到的版面（缩编 / 齐页 / 超页、是否冒用证书），
   再用各次回执判断是否还要补印。

所有回执在生成时深拷贝版面快照，后续补证不会改动已留档的交稿。
"""
from __future__ import annotations

import copy
import re
from datetime import date
from typing import Any, Iterable

from app.store import store

SCENARIO_PUBLICATION_ID = 4
SCENARIO_AUTH_IDS = (1, 2, 3)
SCENARIO_RECEIPTS = ("QY-0001", "QY-0002", "QY-0003")

_CATALOGUE_READY = False


# ── 基础工具 ─────────────────────────────────────────────────────

def _now() -> str:
    return date.today().isoformat()


def _next_no(prefix: str, rows: Iterable[dict[str, Any]], field: str) -> str:
    """按已有编号生成下一个流水号，如 TASK-0003 / FY-0002。"""
    numbers: list[int] = []
    for row in rows:
        match = re.search(r"(\d+)$", str(row.get(field, "")))
        if match:
            numbers.append(int(match.group(1)))
    return f"{prefix}-{max(numbers, default=0) + 1:04d}"


def _work_name(work_id: int | None) -> str:
    work = store.find("creation_work", int(work_id)) if work_id else None
    return str(work.get("作品名称", "")) if work else ""


def _auth_for_page(page: dict[str, Any]) -> dict[str, Any] | None:
    auth_id = page.get("认证ID")
    if auth_id:
        auth = store.find("authentication", int(auth_id))
        if auth is not None:
            return auth
    work_id = page.get("作品ID")
    if work_id:
        for auth in store.rows("authentication"):
            if str(auth.get("作品ID", "")) == str(work_id):
                return auth
    return None


def auth_issued(auth: dict[str, Any] | None) -> bool:
    """认证已签发：状态为已确认，且凭封样取用回执绑定了实物。"""
    if auth is None:
        return False
    return (
        auth.get("status") == "已确认"
        and bool(str(auth.get("封样取用回执") or "").strip())
        and bool(auth.get("作品ID"))
    )


def _refresh_page(pub: dict[str, Any], page: dict[str, Any]) -> None:
    auth = _auth_for_page(page)
    issued = auth_issued(auth)
    page["证书状态"] = "已发证" if issued else "缺证"
    page["版面状态"] = "已证实版面" if issued else "仍待核版面"
    page["认证标签"] = "已认证" if issued else "待核"
    if auth is not None:
        page["认证ID"] = auth.get("id")
        page["认证类型"] = auth.get("认证类型", "")


def _refresh_catalogue(pub: dict[str, Any]) -> None:
    pages = pub.get("图录版面") or []
    for page in pages:
        _refresh_page(pub, page)
    missing = [page for page in pages if page.get("证书状态") != "已发证"]
    pub["缺证数量"] = len(missing)
    pub["缺证版面"] = [page.get("版面号") for page in missing]
    pub["缺证异常"] = bool(missing)
    pub["abnormal"] = bool(missing)
    open_tasks = any(t.get("状态") == "待办" for t in pub.get("图录任务") or [])
    unverified = any(not r.get("核验记录") for r in pub.get("付印回执") or [])
    pub["pending"] = bool(missing) or open_tasks or unverified or pub.get("图录状态") == "缺证待办"
    if missing:
        if pub.get("图录状态") not in ("已送审", "付印中", "已留档"):
            pub["图录状态"] = "缺证待办"
    elif pub.get("图录状态") in ("缺证待办", "已送审"):
        pub["图录状态"] = "已补证"
    if not missing:
        for task in pub.get("图录任务") or []:
            if task.get("类型") == "缺证图录送审" and task.get("状态") == "待办":
                task["状态"] = "已办理"
                task["办理日期"] = _now()
                task["说明"] = "证书已补齐，缺证送审任务自动办结"


def _catalogue_rows() -> list[dict[str, Any]]:
    return [row for row in store.rows("publication") if row.get("图录版面")]


def _find_catalogue(publication_id: int) -> dict[str, Any] | None:
    pub = store.find("publication", publication_id)
    if pub is None or not pub.get("图录版面"):
        return None
    return pub


def _page_by_no(pub: dict[str, Any], page_no: str) -> dict[str, Any] | None:
    for page in pub.get("图录版面") or []:
        if str(page.get("版面号")) == str(page_no):
            return page
    return None


def _find_receipt(receipt_no: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for pub in _catalogue_rows():
        for receipt in pub.get("付印回执") or []:
            if str(receipt.get("回执号")) == str(receipt_no):
                return pub, receipt
    return None


def _task(pub: dict[str, Any], task_type: str, actor: str, *, pages: list[str] | None = None,
          note: str = "", receipt_no: str = "") -> dict[str, Any]:
    tasks = pub.setdefault("图录任务", [])
    task = {
        "任务号": _next_no("TASK", tasks, "任务号"),
        "类型": task_type,
        "提交人": actor,
        "状态": "待办",
        "说明": note,
        "关联版面": list(pages or []),
        "提交日期": _now(),
    }
    if receipt_no:
        task["封样取用回执"] = receipt_no
    tasks.append(task)
    pub["pending"] = True
    return task


def _resolve_tasks(pub: dict[str, Any], task_type: str, *, page_no: str = "") -> None:
    for task in pub.get("图录任务") or []:
        if task.get("类型") != task_type or task.get("状态") != "待办":
            continue
        if page_no and page_no not in (task.get("关联版面") or []):
            continue
        task["状态"] = "已办理"
        task["办理日期"] = _now()


# ── 示例场景：县馆小册三件展品，两件已证，末件待补证 ───────────────

def ensure_scenario() -> dict[str, Any]:
    """建立县馆小册场景；可重复调用，已有图录时只补齐关键绑定。"""
    global _CATALOGUE_READY

    for auth_id, work_id, receipt_no in zip(SCENARIO_AUTH_IDS, (1, 2, 3), SCENARIO_RECEIPTS):
        auth = store.find("authentication", auth_id)
        work = store.find("creation_work", work_id)
        if auth is None or work is None or auth.get("图录场景初始化"):
            continue
        auth["作品ID"] = work_id
        auth["作品名称"] = work.get("作品名称", "")
        auth["封样取用回执"] = receipt_no
        if auth_id == 3:
            # 末件审核已完成，但认证尚未签发；补证员已递交签发依据。
            auth["status"] = "待确认"
            auth["pending"] = True
            auth["签发状态"] = "待签发"
            auth["备注说明"] = "末件审核完成，依据封样取用回执待补证签发"
        else:
            auth["status"] = "已确认"
            auth["pending"] = False
            auth["签发状态"] = "已签发"
        auth["图录场景初始化"] = True

    exhibition = store.find("exhibition", 1)
    if exhibition is not None:
        exhibition["展品ID列表"] = [1, 2, 3]
        exhibition["传承人ID列表"] = [1, 2, 3]
        exhibition["展品名称"] = [_work_name(i) for i in (1, 2, 3)]
        exhibition["参展传承人"] = [
            store.find("artisan", i).get("姓名", "") if store.find("artisan", i) else "?"
            for i in (1, 2, 3)
        ]

    pub = store.find("publication", SCENARIO_PUBLICATION_ID)
    if pub is None:
        pub = {
            "id": SCENARIO_PUBLICATION_ID,
            "status": "待确认",
            "pending": True,
            "abnormal": True,
            "出版物名称": "县馆非遗图录·小册",
            "编著者": "县馆编辑部",
            "出版社": "县馆印务",
            "出版日期": "",
            "登记编号": "PUBL-0004",
            "负责人": "县馆编辑部",
            "生效版本": "v1",
            "备注说明": "县展三件展品，两件已证，末件待补证",
            "图录类型": "县馆小册",
            "关联展览ID": 1,
            "图录状态": "缺证待办",
            "图录版面": [],
            "图录任务": [],
            "付印回执": [],
        }
        store.rows("publication").append(pub)

    if not pub.get("图录版面"):
        pub["图录版面"] = [
            {"版面号": "P1", "作品ID": 1, "作品名称": _work_name(1), "认证ID": 1},
            {"版面号": "P2", "作品ID": 2, "作品名称": _work_name(2), "认证ID": 2},
            {"版面号": "P3", "作品ID": 3, "作品名称": _work_name(3), "认证ID": 3},
        ]

    if not _CATALOGUE_READY:
        # 编者提交县展印样请求的同时，补证员递交末件签发依据；两笔都待办。
        if not any(t.get("类型") == "县展印样请求" for t in pub.get("图录任务") or []):
            _task(
                pub, "县展印样请求", "编辑",
                pages=["P1", "P2"],
                note="县展可先送两件已证作品的印样，也可等末件一同出册",
            )
        if not any(t.get("类型") == "末件签发依据" for t in pub.get("图录任务") or []):
            _task(
                pub, "末件签发依据", "补证员", pages=["P3"],
                note="末件审核完成，依据封样取用回执申请补证签发",
                receipt_no="QY-0003",
            )
        _CATALOGUE_READY = True

    _refresh_catalogue(pub)
    if pub.get("图录状态") not in ("已送审", "已补证", "付印中", "已留档"):
        pub["图录状态"] = "缺证待办"
    return {"ok": True, "publication_id": pub["id"], "message": "县馆小册图录场景已就绪"}


# ── 缺证图录送审 ─────────────────────────────────────────────────

def create_catalogue(
    name: str,
    publication_date: str,
    pages: list[dict[str, Any]],
    *,
    editor: str = "",
    publisher: str = "",
) -> dict[str, Any]:
    """登记图录出版物：书名、出版日期与逐版面的作品/认证绑定。"""
    if not str(name or "").strip():
        return {"ok": False, "message": "图录必须登记书名"}
    if not str(publication_date or "").strip():
        return {"ok": False, "message": "图录必须登记出版日期"}
    if not pages:
        return {"ok": False, "message": "图录至少要有一个版面"}

    row_id = max((int(row.get("id", 0)) for row in store.rows("publication")), default=0) + 1
    catalogue_pages: list[dict[str, Any]] = []
    for page in pages:
        page_no = str(page.get("版面号") or "").strip()
        if not page_no:
            return {"ok": False, "message": "版面号不能为空"}
        if any(item["版面号"] == page_no for item in catalogue_pages):
            return {"ok": False, "message": f"版面号重复：{page_no}"}
        work_id = page.get("作品ID")
        if work_id and store.find("creation_work", int(work_id)) is None:
            return {"ok": False, "message": f"作品 {work_id} 不存在"}
        auth_id = page.get("认证ID")
        if auth_id and store.find("authentication", int(auth_id)) is None:
            return {"ok": False, "message": f"认证 {auth_id} 不存在"}
        catalogue_pages.append({
            "版面号": page_no,
            "作品ID": work_id,
            "作品名称": _work_name(work_id),
            "认证ID": auth_id,
        })

    pub = {
        "id": row_id,
        "status": "待确认",
        "pending": True,
        "abnormal": False,
        "出版物名称": name,
        "编著者": editor,
        "出版社": publisher,
        "出版日期": publication_date,
        "登记编号": f"PUBL-{row_id:04d}",
        "负责人": editor,
        "生效版本": "v1",
        "备注说明": "",
        "图录类型": "图录",
        "图录状态": "缺证待办",
        "图录版面": catalogue_pages,
        "图录任务": [],
        "付印回执": [],
    }
    store.rows("publication").append(pub)
    _refresh_catalogue(pub)
    return {
        "ok": True,
        "message": f"图录《{name}》已登记，缺证版面：{'、'.join(pub.get('缺证版面') or []) or '无'}",
        "catalogue": catalogue_summary(row_id),
    }


def add_catalogue_page(
    publication_id: int,
    page_no: str,
    work_id: int | None = None,
    authentication_id: int | None = None,
) -> dict[str, Any]:
    """补证后新增版面：原回执不覆盖新页，新页必须另行核对。"""
    pub = _find_catalogue(publication_id)
    if pub is None:
        return {"ok": False, "message": f"图录 {publication_id} 不存在或不是图录出版物"}
    page_no = str(page_no or "").strip()
    if not page_no:
        return {"ok": False, "message": "版面号不能为空"}
    if _page_by_no(pub, page_no) is not None:
        return {"ok": False, "message": f"图录中已存在版面 {page_no}"}
    if work_id and store.find("creation_work", int(work_id)) is None:
        return {"ok": False, "message": f"作品 {work_id} 不存在"}
    if authentication_id and store.find("authentication", int(authentication_id)) is None:
        return {"ok": False, "message": f"认证 {authentication_id} 不存在"}

    auth = store.find("authentication", int(authentication_id)) if authentication_id else None
    if auth is not None and work_id and str(auth.get("作品ID")) != str(work_id):
        return {"ok": False, "message": "认证绑定的实物与新增版面作品不一致"}

    page = {
        "版面号": page_no,
        "作品ID": work_id or (auth.get("作品ID") if auth else None),
        "作品名称": _work_name(work_id or (auth.get("作品ID") if auth else None)),
        "认证ID": authentication_id,
    }
    pub.setdefault("图录版面", []).append(page)
    _refresh_catalogue(pub)
    return {
        "ok": True,
        "message": f"版面 {page_no} 已加入图录，需另行开付印回执核对",
        "page": copy.deepcopy(page),
        "catalogue": catalogue_summary(publication_id),
    }


def reprint_status(publication_id: int) -> dict[str, Any] | None:
    """按各次回执的最近核对结果判断是否还要补印。"""
    summary = catalogue_summary(publication_id)
    if summary is None:
        return None
    receipts = summary.get("付印回执") or []
    pending_receipts = [
        item["回执号"] for item in receipts
        if not item.get("最近核验")
    ]
    reprint_receipts = [
        item["回执号"] for item in receipts
        if item.get("最近核验") and item["最近核验"].get("需补印")
    ]
    missing_pages = sorted({
        page for item in receipts
        for page in ((item.get("最近核验") or {}).get("缺页") or [])
    })
    misuse_pages = sorted({
        entry.get("版面号") for item in receipts
        for entry in ((item.get("最近核验") or {}).get("冒用证书") or [])
    })
    pending_pages = sorted({
        str(page.get("版面号")) for page in summary.get("图录版面") or []
        if page.get("证书状态") != "已发证"
    })
    return {
        "出版物ID": publication_id,
        "出版物名称": summary.get("出版物名称"),
        "回执数": len(receipts),
        "待核对回执": pending_receipts,
        "需补印回执": reprint_receipts,
        "缺页": missing_pages,
        "冒用证书版面": misuse_pages,
        "仍待核版面": pending_pages,
        "是否需补印": bool(reprint_receipts or missing_pages or misuse_pages),
    }


def submit_review(publication_id: int, actor: str = "编辑") -> dict[str, Any]:
    """缺证图录送审入口：缺证异常不再把编者挡在办理之外。"""
    pub = _find_catalogue(publication_id)
    if pub is None:
        return {"ok": False, "message": f"图录 {publication_id} 不存在或不是图录出版物"}
    _refresh_catalogue(pub)
    if not pub.get("缺证数量"):
        return {"ok": False, "message": "图录没有缺证版面，无需按缺证送审"}
    if pub.get("图录状态") != "已送审":
        pub["图录状态"] = "已送审"
        pub["status"] = "待确认"
        pub["pending"] = True
        if not any(t.get("类型") == "缺证图录送审" and t.get("状态") == "待办"
                   for t in pub.get("图录任务") or []):
            _task(
                pub, "缺证图录送审", actor,
                pages=list(pub.get("缺证版面") or []),
                note=f"图录存在 {pub['缺证数量']} 个缺证版面，先送审后补证",
            )
        message = f"缺证图录已送审，仍待补证版面：{'、'.join(pub.get('缺证版面') or [])}"
    else:
        message = "缺证图录已在送审中，可继续办理补证和付印"
    return {"ok": True, "message": message, "catalogue": catalogue_summary(publication_id)}


def file_issuance_basis(
    publication_id: int,
    authentication_id: int,
    receipt_no: str,
    actor: str = "补证员",
) -> dict[str, Any]:
    """补证员递交末件签发依据；只是待办依据，签发与否仍由认证服务判断。"""
    pub = _find_catalogue(publication_id)
    if pub is None:
        return {"ok": False, "message": f"图录 {publication_id} 不存在"}
    auth = store.find("authentication", authentication_id)
    if auth is None:
        return {"ok": False, "message": f"认证 {authentication_id} 不存在"}
    if not str(receipt_no or "").strip():
        return {"ok": False, "message": "递交签发依据必须带封样取用回执"}
    page = next(
        (p for p in pub.get("图录版面") or [] if str(p.get("认证ID")) == str(authentication_id)),
        None,
    )
    if page is None:
        return {"ok": False, "message": "该认证没有对应的图录版面"}
    auth["封样取用回执"] = receipt_no
    if auth.get("status") != "已确认":
        auth["签发状态"] = "待签发"
    _task(
        pub, "末件签发依据", actor, pages=[str(page.get("版面号"))],
        note="补证员递交末件签发依据", receipt_no=receipt_no,
    )
    return {"ok": True, "message": "末件签发依据已递交，等待认证签发"}


# ── 补证签发 ─────────────────────────────────────────────────────

def issue_authentication(authentication_id: int, receipt_no: str | None = None) -> dict[str, Any]:
    """依据封样取用回执签发认证，并同步图录版面证书状态。"""
    auth = store.find("authentication", authentication_id)
    if auth is None:
        return {"ok": False, "message": f"认证 {authentication_id} 不存在"}
    if not auth.get("作品ID"):
        return {"ok": False, "message": "认证尚未绑定需要签发的实物作品"}

    current = str(auth.get("封样取用回执") or "").strip()
    provided = str(receipt_no or "").strip()
    if not current and not provided:
        return {"ok": False, "message": "缺少封样取用回执，不能签发认证"}
    if current and provided and current != provided:
        return {
            "ok": False,
            "message": f"封样取用回执不一致：登记为 {current}，递交为 {provided}",
        }
    if not current:
        auth["封样取用回执"] = provided

    auth["status"] = "已确认"
    auth["pending"] = False
    auth["abnormal"] = False
    auth["签发状态"] = "已签发"
    auth["签发日期"] = _now()

    touched: list[str] = []
    for pub in _catalogue_rows():
        for page in pub.get("图录版面") or []:
            if str(page.get("认证ID")) == str(authentication_id) or (
                page.get("作品ID") and str(page.get("作品ID")) == str(auth.get("作品ID"))
            ):
                _refresh_page(pub, page)
                if page.get("证书状态") == "已发证":
                    touched.append(f"{pub.get('出版物名称')}:{page.get('版面号')}")
                    _resolve_tasks(pub, "末件签发依据", page_no=str(page.get("版面号")))
        _refresh_catalogue(pub)

    message = f"认证已凭封样取用回执 {auth.get('封样取用回执')} 签发"
    if touched:
        message += f"，已证实版面：{'、'.join(touched)}"
    return {"ok": True, "message": message, "entry": auth}


# ── 付印回执 ─────────────────────────────────────────────────────

def create_print_receipt(
    publication_id: int,
    page_nos: list[str],
    *,
    actor: str = "编辑",
    labels: dict[str, str] | None = None,
    note: str = "",
    purpose: str = "付印",
) -> dict[str, Any]:
    """登记付印回执：只覆盖实际列出的版面，生成不可改动的版面快照。"""
    pub = _find_catalogue(publication_id)
    if pub is None:
        return {"ok": False, "message": f"图录 {publication_id} 不存在或不是图录出版物"}
    _refresh_catalogue(pub)
    if pub.get("图录状态") == "缺证待办":
        return {"ok": False, "message": "缺证图录尚未送审，请先办理缺证图录送审"}

    requested = [str(no).strip() for no in page_nos if str(no).strip()]
    if not requested:
        return {"ok": False, "message": "付印回执必须列出实际交付的版面"}
    if len(set(requested)) != len(requested):
        return {"ok": False, "message": "付印回执版面重复"}

    pages = [page for page in pub.get("图录版面") or [] if str(page.get("版面号")) in requested]
    if len(pages) != len(requested):
        known = {str(page.get("版面号")) for page in pub.get("图录版面") or []}
        unknown = sorted(set(requested) - known)
        return {"ok": False, "message": f"图录中没有这些版面：{'、'.join(unknown)}"}

    labels = labels or {}
    snapshots: list[dict[str, Any]] = []
    for page in pages:
        no = str(page.get("版面号"))
        claimed = str(labels.get(no, "")).strip()
        if claimed == "已认证" and page.get("证书状态") != "已发证":
            return {
                "ok": False,
                "message": f"版面 {no} 的作品认证未签发，不能带着已认证标签付印",
            }
        snapshots.append({
            "版面号": no,
            "作品ID": page.get("作品ID"),
            "作品名称": page.get("作品名称") or _work_name(page.get("作品ID")),
            "认证ID": page.get("认证ID"),
            "证书状态": page.get("证书状态"),
            "认证标签": page.get("认证标签"),
            "版面状态": page.get("版面状态"),
            "认证标签取值": claimed or page.get("认证标签"),
        })

    all_pages = [str(page.get("版面号")) for page in pub.get("图录版面") or []]
    covered = [str(page.get("版面号")) for page in snapshots]
    if set(covered) == set(all_pages):
        coverage = "齐页"
    elif set(covered) < set(all_pages):
        coverage = "缩编"
    else:
        coverage = "超页"

    receipts = pub.setdefault("付印回执", [])
    receipt = {
        "回执号": _next_no("FY", receipts, "回执号"),
        "出版物ID": pub.get("id"),
        "出版物名称": pub.get("出版物名称"),
        "用途": purpose,
        "版面列表": copy.deepcopy(snapshots),
        "版面情况": coverage,
        "图录全部版面": list(all_pages),
        "提交人": actor,
        "提交日期": _now(),
        "备注": note,
        "已留档": True,
        "核验记录": [],
    }
    receipts.append(receipt)
    pub["图录状态"] = "付印中"
    if purpose == "印样":
        _resolve_tasks(pub, "县展印样请求")
    message = (
        f"{purpose}回执 {receipt['回执号']} 已登记，覆盖版面：{'、'.join(covered)}"
        f"（{coverage}）"
    )
    return {"ok": True, "message": message, "receipt": copy.deepcopy(receipt)}


def get_receipt(receipt_no: str) -> dict[str, Any] | None:
    found = _find_receipt(receipt_no)
    if found is None:
        return None
    pub, receipt = found
    _refresh_catalogue(pub)
    return copy.deepcopy(receipt)


def verify_receipt(
    receipt_no: str,
    actual_pages: list[str],
    claimed_labels: dict[str, str] | None = None,
    *,
    operator: str = "印务",
) -> dict[str, Any]:
    """印务核对实际收到的版面：缩编/齐页/超页、是否冒用证书、是否补印。"""
    found = _find_receipt(receipt_no)
    if found is None:
        return {"ok": False, "message": f"付印回执 {receipt_no} 不存在"}
    pub, receipt = found
    _refresh_catalogue(pub)

    snapshot_pages = [str(item.get("版面号")) for item in receipt.get("版面列表") or []]
    snapshot_by_no = {str(item.get("版面号")): item for item in receipt.get("版面列表") or []}
    all_pages = [str(no) for no in receipt.get("图录全部版面") or [
        str(page.get("版面号")) for page in pub.get("图录版面") or []
    ]]
    actual = [str(no).strip() for no in actual_pages if str(no).strip()]
    actual_set = set(actual)
    claimed_labels = claimed_labels or {}

    missing = [no for no in snapshot_pages if no not in actual_set]
    extra = [no for no in actual if no not in snapshot_pages]

    if not actual:
        coverage = "未送达"
    elif not missing and not extra:
        coverage = "齐页"
    elif missing and extra:
        coverage = "缺页且超页"
    elif missing:
        coverage = "缩编"
    else:
        coverage = "超页"

    if set(actual) == set(all_pages):
        catalogue_coverage = "齐页"
    elif actual_set < set(all_pages):
        catalogue_coverage = "缩编"
    elif actual_set > set(all_pages):
        catalogue_coverage = "超页"
    else:
        catalogue_coverage = "缺页且超页"

    misuse: list[dict[str, Any]] = []
    for no in actual:
        claimed = str(claimed_labels.get(no, "")).strip()
        if not claimed:
            continue
        snapshot = snapshot_by_no.get(no)
        if snapshot and claimed == "已认证" and snapshot.get("证书状态") != "已发证":
            misuse.append({"版面号": no, "冒用标签": claimed, "实际证书状态": snapshot.get("证书状态")})
            continue
        if claimed == "已认证":
            page = _page_by_no(pub, no)
            auth = _auth_for_page(page) if page else None
            if not auth_issued(auth):
                misuse.append({"版面号": no, "冒用标签": claimed, "实际证书状态": "缺证"})

    uncovered = [
        no for no in extra
        if not any(
            no == str(item.get("版面号"))
            for other in pub.get("付印回执") or []
            for item in other.get("版面列表") or []
        )
    ]

    needs_reprint = bool(missing or misuse)
    if coverage == "未送达":
        needs_reprint = True
    result = {
        "ok": True,
        "回执号": receipt_no,
        "版面情况": coverage,
        "图录完整性": catalogue_coverage,
        "实收版面": actual,
        "回执版面": snapshot_pages,
        "缺页": missing,
        "多页": extra,
        "未覆盖版面": uncovered,
        "冒用证书": misuse,
        "需补印": needs_reprint,
        "需另行开回执": bool(uncovered),
        "核对人": operator,
        "核对日期": _now(),
    }
    if misuse:
        result["结论"] = "发现证书缺失版面冒用已认证标签，需补印并追查依据"
    elif coverage == "未送达":
        result["结论"] = "版面未送达，需补印"
    elif missing and extra:
        result["结论"] = (
            f"缺页 {'、'.join(missing)} 且多出 {'、'.join(extra)}，"
            "缺页需补印，多出页面须另行开回执核对"
        )
    elif missing:
        result["结论"] = "实际版面少于回执版面，属缩编，需补印缺页"
    elif extra:
        result["结论"] = "实收版面多于本回执覆盖范围，多出页面须另行开回执核对"
    else:
        result["结论"] = "版面齐页且无冒用证书，无需补印"

    receipt.setdefault("核验记录", []).append(copy.deepcopy(result))
    return result


# ── 查询与汇总 ───────────────────────────────────────────────────

def catalogue_summary(publication_id: int) -> dict[str, Any] | None:
    pub = _find_catalogue(publication_id)
    if pub is None:
        return None
    _refresh_catalogue(pub)
    receipts = []
    for receipt in pub.get("付印回执") or []:
        item = copy.deepcopy(receipt)
        item["最近核验"] = item["核验记录"][-1] if item.get("核验记录") else None
        receipts.append(item)
    pending_tasks = [t for t in pub.get("图录任务") or [] if t.get("状态") == "待办"]
    return {
        "出版物ID": pub.get("id"),
        "出版物名称": pub.get("出版物名称"),
        "出版日期": pub.get("出版日期"),
        "图录状态": pub.get("图录状态"),
        "缺证异常": pub.get("缺证异常"),
        "缺证数量": pub.get("缺证数量"),
        "缺证版面": pub.get("缺证版面"),
        "图录版面": copy.deepcopy(pub.get("图录版面") or []),
        "图录任务": copy.deepcopy(pub.get("图录任务") or []),
        "待办任务": copy.deepcopy(pending_tasks),
        "付印回执": receipts,
        "是否需补印": any(
            item.get("最近核验") and item["最近核验"].get("需补印") for item in receipts
        ),
    }


def list_catalogues() -> list[dict[str, Any]]:
    return [
        summary for pub in _catalogue_rows()
        if (summary := catalogue_summary(int(pub["id"]))) is not None
    ]


def pending_tasks() -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for pub in _catalogue_rows():
        for task in pub.get("图录任务") or []:
            if task.get("状态") == "待办":
                item = copy.deepcopy(task)
                item["出版物ID"] = pub.get("id")
                item["出版物名称"] = pub.get("出版物名称")
                tasks.append(item)
    return tasks
