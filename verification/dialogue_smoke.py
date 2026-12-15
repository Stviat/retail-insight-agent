"""Exercise real UI questions via localhost with an unavailable, instrumented model.

From the project root: python verification/dialogue_smoke.py
The browser, ledger and event history are disposable. No provider key required.
"""

import os
import re
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import workbench


@contextmanager
def app_test():
    # ui_smoke.py runs its suite on import. Use the same isolated setup here,
    # with interception installed before even the first page request.
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-sentinel"}),
        patch.object(workbench.planner, "_invoke", side_effect=OSError("offline")) as provider,
        socket.socket() as sock,
    ):
        app = workbench.create_app(Path(tmp) / "books")
        sock.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        errors, plans = [], []

        def intercept(route):
            request = route.request
            if not request.url.startswith(address):
                errors.append("nonlocal browser request blocked")
                return route.abort()
            path = request.url[len(address) :]
            if path == "api/meta":
                response = route.fetch()
                return route.fulfill(response=response, json={**response.json(), "configured": True})
            if path == "api/plan":
                plans.append(request.post_data_json.get("use_model", True))
            return route.continue_()

        try:
            for _ in range(120):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started, "test service did not start"
            with sync_playwright() as pl:
                browser = pl.chromium.launch(
                    headless=True, executable_path=os.getenv("CHROME_PATH") or None
                )
                try:
                    ctx = browser.new_context(locale="zh-CN", viewport={"width": 1366, "height": 860})
                    ctx.route("**/*", intercept)
                    page = ctx.new_page()
                    page.set_default_timeout(10000)
                    page.on("pageerror", lambda error: errors.append(str(error)[:150]))
                    page.goto(address)
                    ready(page)
                    assert page.evaluate("useModel && meta.configured")
                    yield page, provider
                    assert not errors, errors
                    assert len(ctx.pages) == 1
                    print(
                        f"Browser regression OK. Plan POSTs: {len(plans)}, provider attempts: {provider.call_count}."
                    )
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            worker.join(5)


def ready(page):
    page.wait_for_function(
        "()=>typeof job!=='undefined' && job?.state==='done' && !requesting"
    )


def state(page):
    return page.evaluate("""() => ({
        scope:sc, job:job?.id, phase:job?.state, draft, note, editFirst, adopted,
        results:rs.map(r=>[r.store,r.current.cents,r.previous.cents])
    })""")


def ask(page, provider, text, *, preserve=True):
    before = state(page)
    n = page.locator("#log .bubble").count()
    page.fill("#message", text)
    page.click("#send")
    page.wait_for_function(
        """n => !requesting && [...document.querySelectorAll('#log .bubble')].slice(n)
            .some(b=>b.matches('.assistant,.problem'))""",
        arg=n,
    )
    assert provider.call_count == 0, f"{text} unexpectedly tried to call a model"
    if preserve:
        assert before == state(page), f"{text} changed the task or report"
    replies = page.locator("#log .bubble").all_inner_texts()[n:]
    assert len(replies) >= 2, replies
    reply = replies[-1]
    assert "无法连接" not in reply and "请补充要分析的门店" not in reply, reply
    assert page.evaluate("useModel"), "local help must not switch off the selected model"
    return re.sub(r"[\s,，]", "", reply)


def contains(text, *patterns):
    for pattern in patterns:
        assert re.search(pattern, text), (pattern, text)


def amount(text, value):
    integer, fraction = value.split(".")
    decimal = r"\." + fraction
    if fraction == "00":
        decimal = r"(?:\.0{1,2})?"
    elif fraction.endswith("0"):
        decimal += "?"
    contains(text, rf"(?<![\d.]){integer}{decimal}(?![\d.])")


def select(page, book):
    page.select_option("#book", book)
    ready(page)
    assert page.evaluate("sc.dataset") == book


def original_questions(page, provider):
    assert state(page)["scope"]["stores"] == ["S01", "S02"]
    reply = ask(page, provider, "三家的净收款是多少", preserve=False)
    contains(reply, "合计|总计|一共|共计|共收|总额|总净收款")
    amount(reply, "27141.50")
    for store, value in [("S01", "6448.50"), ("S02", "11655.00"), ("S03", "9038.00")]:
        contains(reply, store)
        amount(reply, value)
    reply = ask(page, provider, "平均每家店能赚多少钱", preserve=False)
    contains(reply, "利润|盈利", "净收款", "成本|费用|开支|进货")
    amount(reply, "9047.17")

    reply = ask(page, provider, "扣除退款是在什么基础上扣的")
    contains(reply, "实付|支付|收款|实收", "退款", "扣|减|−|-")
    reply = ask(page, provider, "净收款是什么意思")
    contains(reply, "退款", "实付|支付|收款|实收", "扣|减|−|-")
    reply = ask(page, provider, "净收款和净额有什么区别")
    contains(reply, "净收款", "订单净额", "发生|实际|当期", "订单|原支付")
    reply = ask(page, provider, "这个虚线是什么意思")
    contains(reply, "虚线", "上期|上一|前一|对照", "本期|当前")
    assert not page.locator("#log [data-basis]").count()
    print("Original six questions answered locally in model mode.")


def context_checks(page, provider):
    select(page, "classic")
    reply = ask(page, provider, "净收款和净额有什么区别")
    for expected in ("170.00", "150.00"):
        amount(reply, expected)
    page.locator('[data-ref="R2"]').first.click()
    page.click("#drawer [data-close]")
    reply = ask(page, provider, "为什么扣这笔退款")
    contains(reply, "R2|订单B", "订单|支付")
    amount(reply, "50.00")
    select(page, "gap")
    reply = ask(page, provider, "为什么扣这笔退款", preserve=False)
    assert "R2" not in reply and "订单B" not in reply, reply
    reply = ask(page, provider, "S01的净收款是多少", preserve=False)
    contains(reply, "缺|漏传|不完整|不全|不可报|暂不能|无法|未齐")
    assert not re.search(
        r"净收款(?:合计|为|是|共计|[:：])*(?:¥|￥)?(?:0|170|150|200)(?:\.00)?(?:元|$|。)", reply
    ), reply
    print("Classic, selected refund, dataset reset and incomplete ledger OK.")


def additional_checks(page, provider):
    select(page, "demo")
    # Changing the point is a local action. The question must bind to that date.
    before=state(page)
    page.locator('.mainK .explainKpi').click()
    page.wait_for_function("()=>!requesting && document.querySelector('#log .bubble:last-child').innerText.includes('顾客实付')")
    assert state(page)==before
    page.locator('button.legend').click()
    page.wait_for_function("()=>document.querySelector('#log .bubble:last-child').innerText.includes('灰色虚线')")
    assert state(page)==before
    page.locator(".point[data-at='2']").click()
    assert "11-25" in page.inner_text("#focusHint")
    point = ask(page, provider, "这个点是多少？")
    contains(point, "11-25", "11-18")
    assert page.locator(".point.selected").count() == 1
    page.click("[data-blur]")
    assert page.locator("#focusHint").is_hidden()
    ask(page, provider, "S02 的净收款是多少", preserve=False)
    small = ask(page, provider, "平均每家店能赚多少")
    amount(small, "11655.00")
    assert "S03" not in small
    total = ask(page, provider, "三家门店净收款合计是多少", preserve=False)
    amount(total, "27141.50")
    before = state(page)
    assert "S03" in before["scope"]["stores"]
    # One clarification can contain a separate explanation without losing its buttons.
    page.click("#mode")
    page.click("[data-engine=local]")
    page.fill("#message", "上周销售扣掉退款还剩多少？")
    page.click("#send")
    page.wait_for_selector("#log [data-basis=cash_net]")
    pending = state(page)
    assert pending["draft"] is not None
    page.click("#mode")
    page.click("[data-engine=model]")
    ask(page, provider, "什么叫订单净额？")
    assert state(page) == pending and page.locator("#log [data-basis]").count() == 3
    page.click("#log [data-basis=order_net]")
    ready(page)
    assert state(page)["scope"]["metric"] == "order_net"
    page.click("#openReport")
    page.click("[data-act=note]")
    page.fill("#reportNote", "验收备注")
    page.click("[data-act=saveNote]")
    page.click("[data-act=adopt]")
    assert state(page)["adopted"]
    ask(page, provider, "净收款和净额有什么区别")
    ask(page, provider, "这个虚线是什么意思")
    assert "验收备注" in page.inner_text("#content")
    assert provider.call_count == 0
    page.set_viewport_size({"width": 390, "height": 844})
    select(page, "demo")
    ask(page, provider, "这条灰色线代表什么？")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print("Point, period, average, pending clarification, report and mobile checks OK.")


def inject_outage(page, provider):
    # The transport is a local stub that raises OSError. The user must opt in to retry.
    select(page, "demo")
    before = state(page)
    page.fill("#message", "只看第一家，重点分析退款")
    page.click("#send")
    page.wait_for_selector(".retryLocal")
    assert state(page) == before
    assert provider.call_count == 1
    page.click(".retryLocal")
    ready(page)
    assert state(page)["scope"]["stores"] == ["S01"]
    assert page.evaluate("useModel")
    assert provider.call_count == 1
    print("Provider failure preserved previous result. One explicit local retry recovered.")


if __name__ == "__main__":
    with app_test() as (page, provider):
        select(page,"demo")  # Historical ledger without cost fields.
        original_questions(page, provider)
        context_checks(page, provider)
        additional_checks(page, provider)
        inject_outage(page, provider)
