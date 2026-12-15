from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import insights
from app import planner

HOME = Path(__file__).resolve().parents[1]
ASSETS = HOME / "studio"
STATE = Path(os.getenv("RETAIL_STUDIO_STATE") or HOME / "state" / "studio").resolve()
BOOKS = {
    "business": dict(
        title="五店经营",
        stores=["S01", "S02", "S03", "S04", "S05"],
        first="2026-06-08",
        start="2026-11-23",
        end="2026-11-30",
        cutoff="2026-12-07",
    ),
    "demo": dict(
        title="三店收退",
        stores=["S01", "S02", "S03"],
        first="2026-10-12",
        start="2026-11-23",
        end="2026-11-30",
        cutoff="2026-12-07",
    ),
    "classic": dict(
        title="跨周退款",
        stores=["S01", "S02"],
        first="2026-10-31",
        start="2026-11-02",
        end="2026-11-09",
        cutoff="2026-11-16",
    ),
    "gap": dict(
        title="批次漏传",
        stores=["S01", "S02"],
        first="2026-10-31",
        start="2026-11-02",
        end="2026-11-09",
        cutoff="2026-11-16",
    ),
}


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset: Literal["business", "demo", "classic", "gap"]
    stores: list[str] = Field(min_length=1, max_length=5)
    start: str
    end: str
    cutoff: str
    metric: Literal["cash_net", "order_net", "paid"]
    view: Literal["compare", "trend", "refunds", "bridge", "report", "profit", "scenario"]

    @model_validator(mode="after")
    def consistent(self):
        b = BOOKS[self.dataset]
        if self.dataset != "business" and self.view in {"profit", "scenario"}:
            raise ValueError("该样例不含成本")
        if len(set(self.stores)) != len(self.stores) or not set(self.stores).issubset(b["stores"]):
            raise ValueError("请选择当前账本中的门店")
        for day in [self.start, self.end, self.cutoff]:
            if (
                not re.fullmatch(r"\d{4}-\d\d-\d\d", day)
                or date.fromisoformat(day).isoformat() != day
            ):
                raise ValueError("日期格式不正确")
        if not b["first"] <= self.start < self.end <= self.cutoff <= b["cutoff"]:
            raise ValueError("统计期间或退款截止日超出账本范围")
        return self


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=600)
    scope: Scope
    use_model: bool = True


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scope: Scope
    store: str


class Assumptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    rent_yuan: float | None = Field(default=None, ge=0, le=1000000)
    ticket_pct: float = Field(default=0, ge=-100, le=500)
    orders_pct: float = Field(default=0, ge=-100, le=500)
    staff_yuan: float = Field(default=0, ge=0, le=1000000)


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scope: Scope
    changes: Assumptions


class LocalBooks:
    """Only immutable generated datasets. The cache never holds prompts, keys or prose."""

    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.Lock()
        self.paths = {}
        self.results = OrderedDict()

    def fetch(self, scope, store):
        tag = (scope.dataset, store, scope.start, scope.end, scope.cutoff, scope.metric)
        with self.lock:
            if tag in self.results:
                self.results.move_to_end(tag)
                return self.results[tag], True
            if scope.dataset not in self.paths:
                self.root.mkdir(parents=True, exist_ok=True)
                self.paths[scope.dataset] = insights.ensure_demo(self.root, scope.dataset)
            stats = insights.analyze(self.paths[scope.dataset], *tag[1:])
            if stats["store"] != store or stats["metric"] != scope.metric:
                raise ValueError("分析工具返回范围不符")
            if scope.dataset == "business":
                from app.profitability import profit

                stats["profit"] = profit(
                    self.paths[scope.dataset], store, scope.start, scope.end, scope.cutoff
                )
                cur = stats["profit"]["current"]
                if cur["complete"] and cur["net_cents"] != stats["basis"]["order_cents"]:
                    raise ValueError("订单净额未对平")
            self.results[tag] = stats
            if len(self.results) > 80:
                self.results.popitem(last=False)
            return stats, False


def create_app(folder=STATE):
    service = FastAPI(
        title="零售经营分析", version="3.0", docs_url=None, redoc_url=None, openapi_url=None
    )
    books = LocalBooks(folder)
    gate = threading.BoundedSemaphore(2)

    @service.exception_handler(RequestValidationError)
    async def invalid_input(_request, _exc):
        return JSONResponse(
            {"detail": "请求未通过校验，请确认门店、日期和指标后重试。"}, status_code=422
        )

    @service.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.url.hostname
        origin = request.headers.get("origin")
        if host not in {"127.0.0.1", "localhost", "testserver"} or (
            origin and origin != str(request.base_url).rstrip("/")
        ):
            return JSONResponse({"detail": "仅接受本机同源请求"}, status_code=403)
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return JSONResponse({"detail": "请发送 JSON"}, status_code=415)
        res = await call_next(request)
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; img-src 'self' data:"
        )
        return res

    @service.get("/")
    def home():
        return FileResponse(ASSETS / "index.html")

    @service.get("/assets/{file}")
    def asset(file: str):
        if file not in {
            "studio.css",
            "studio.js",
            "views.js",
            "page-help.js",
            "answers.js",
            "metric-focus.js",
            "profit.js",
            "profit.css",
        }:
            raise HTTPException(404)
        return FileResponse(
            ASSETS / file, media_type="text/css" if file.endswith(".css") else "text/javascript"
        )

    @service.get("/api/meta")
    def meta():
        return {"books": BOOKS, "configured": bool(os.getenv("DEEPSEEK_API_KEY", "").strip())}

    @service.post("/api/plan")
    def plan(req: Prompt):
        key = os.getenv("DEEPSEEK_API_KEY", "").strip() if req.use_model else ""
        if (
            not req.message.strip()
            or (key and key in req.message)
            or re.search(
                r"(?i)\bsk-[\w-]{10,}|github_pat_|ghp_\w{12,}|BEGIN (?:RSA )?PRIVATE KEY|[a-z]:[\\/]users[\\/]",
                req.message,
            )
        ):
            raise HTTPException(422, "请只输入公开的经营问题，检查是否包含密钥或个人路径。")

        if not gate.acquire(blocking=False):
            raise HTTPException(429, "还有问题正在处理，请稍后再试。")
        try:
            d = planner.plan(req.message.strip(), req.scope.model_dump(), key or None)
            if req.use_model and not key and not d.get("reply"):
                raise HTTPException(409, "本次服务未配置 DeepSeek，请选择本地分析或配置后重启。")
            scope = Scope.model_validate(d["scope"])
            if (
                scope.dataset != req.scope.dataset
                or d["status"] not in ("ready", "unsupported", "error", "clarify", "explain")
                or d.get("engine") not in ("local", "deepseek")
            ):
                raise ValueError("无效计划")
            return {
                k: d.get(k)
                for k in (
                    "status",
                    "scope",
                    "message",
                    "engine",
                    "usage",
                    "report_first",
                    "note",
                    "reply",
                    "scenario",
                    "from_rent_yuan",
                )
            }
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                502, "未得到可验证的分析计划，已保留当前结果。可重试或使用条件面板。"
            ) from None
        finally:
            gate.release()

    @service.post("/api/step")
    def step(req: Step):
        if req.store not in req.scope.stores:
            raise HTTPException(422, "门店不在当前分析范围")
        start = time.perf_counter()
        try:
            result, hit = books.fetch(req.scope, req.store)
        except Exception:
            raise HTTPException(
                503, "合成账本读取失败，未使用旧结果填补。请重试或检查本地运行环境。"
            ) from None
        return {"result": result, "cached": hit, "ms": round((time.perf_counter() - start) * 1000)}

    @service.post("/api/scenario")
    def scenario(req: Trial):
        if req.scope.dataset != "business":
            raise HTTPException(422, "当前账本没有成本记录，不能试算。")
        if len(req.scope.stores) > 1 and (
            req.changes.rent_yuan is not None or req.changes.staff_yuan
        ):
            raise HTTPException(422, "月租和增员只适用于单店，请先选一家。")
        from app.profitability import simulate

        try:
            cases = []
            for store in req.scope.stores:
                data, _ = books.fetch(req.scope, store)
                sheet = data["profit"]["current"]
                if not sheet["complete"]:
                    raise HTTPException(409, "成本或流水不完整，不能试算。")
                cases.append(
                    {
                        "store": store,
                        "base_cents": sheet["balance_cents"],
                        "estimate": simulate(sheet, **req.changes.model_dump()),
                    }
                )
            return {"cases": cases, "changes": req.changes.model_dump()}
        except ValueError:
            raise HTTPException(422, "试算条件无效，请确认金额和百分比均不超过两位小数。") from None
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "本机账本暂时不可用，请重试。") from None

    return service


app = create_app()
