import os
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import workbench

box = tempfile.TemporaryDirectory()
tmp = Path(box.name)
artifacts = Path(os.getenv("RETAIL_QA_PICTURES") or tmp).resolve()
artifacts.mkdir(exist_ok=True, parents=True)


@contextmanager
def app_test():
    os.environ.pop("DEEPSEEK_API_KEY", None)
    app = workbench.create_app(tmp / "db-tests")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    addr = "http://127.0.0.1:" + str(sock.getsockname()[1]) + "/"
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    errors = []
    t.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        with sync_playwright() as pl:
            b = pl.chromium.launch(headless=True, executable_path=os.environ.get("CHROME_PATH") or None)
            try:
                ctx = b.new_context(
                    viewport={"width": 1440, "height": 960}, accept_downloads=True, locale="zh-CN"
                )
                p = ctx.new_page()
                p.set_default_timeout(6800)
                p.on("pageerror", lambda err: errors.append(str(err)[:120]))
                p.on(
                    "console",
                    lambda m: (
                        errors.append(m.text[:110])
                        if m.type == "error" and "favicon" not in m.text
                        else None
                    ),
                )
                p.goto(addr, wait_until="domcontentloaded")
                yield p, errors
            finally:
                b.close()
    finally:
        server.should_exit = True
        t.join(timeout=4)
        sock.close()


def snap(p, f):
    p.screenshot(path=str(artifacts / (f + ".png")), full_page=True, animations="disabled")


def ready(p):
    p.wait_for_function(
        "()=>typeof job!=='undefined' && job?.state==='done' && !requesting"
    )


def send(p, s):
    p.fill("#message", s)
    p.click("#send")
    p.wait_for_function("()=>!requesting")


def select(p, v):
    p.select_option("#book", v)
    ready(p)


def check_width(p):
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), p.evaluate(
        "[innerWidth,document.documentElement.scrollWidth]"
    )


def in_page(p, s):
    return p.locator("#content").inner_text().find(s) >= 0


def click(p, sel):
    p.locator(sel).first.click()


def check_public_ui(p):
    assert not p.locator(
        "#plan, #studyBtn, #studyBar, #needApproval, [data-cmd=stats], script[src*='study.js']"
    ).count()
    assert p.evaluate("""() => typeof Study === 'undefined' && typeof record === 'undefined'
        && typeof waitApproval === 'undefined' && !performance.getEntriesByType('resource')
            .some(resource => resource.name.includes('/study.js'))""")
    text = p.locator("body").inner_text()
    assert not any(term in text for term in ("分析步骤", "分步确认", "操作统计", "个人自测"))


def check_legacy_storage(p):
    # Seed a disposable origin with an old in-progress task that used the two-store ledger.
    assert p.evaluate("localStorage.length === 0")
    old = p.evaluate("""() => {
        const active = {id:3, uid:'legacy', startedAt:1, round:1, used:0, since:1,
                        problem:0, unnecessary:0};
        const raw = JSON.stringify({version:1, events:[], trials:[], active});
        localStorage.setItem('retail.study.v1', raw);
        return raw;
    }""")
    p.reload()
    ready(p)
    check_public_ui(p)
    assert p.evaluate("sc.dataset") == "business"
    assert p.evaluate("localStorage.getItem('retail.study.v1')") == old
    return old


def overview(p):
    ready(p)
    check_width(p)
    snap(p, "desk")
    assert p.locator(".driver").count() == 2
    assert "18,103.50" in p.locator(".mainK").inner_text()
    assert in_page(p, "3,959.00")
    print("Initial dashboard OK")
    p.click('[data-act="ledger"]')
    assert "S01" in p.locator("#drawerBody").inner_text()
    p.click('[data-act="prior"]')
    p.click("#drawer [data-close]")
    p.click("#edit")
    p.locator("#storeOptions input[value=S03]").check()
    p.click("#filters .primary")
    ready(p)
    assert p.locator(".driver").count() == 3
    send(p, "改成只看第一家，重点分析退款")
    ready(p)
    assert p.evaluate("sc.stores.join()") == "S01" and in_page(p, "S01") and not in_page(p, "S02")
    send(p, "上周销售扣掉退款还剩多少？")
    assert p.locator("[data-basis]").count() == 3
    click(p, "[data-basis=order_net]")
    ready(p)
    assert p.evaluate("sc.metric") == "order_net"
    print("Three stores, then one and scope clarification OK")
    select(p, "classic")
    snap(p, "classic")
    assert in_page(p, "170.00") and in_page(p, "150.00") and in_page(p, "20.00")
    send(p, "把退款观察截止日改为11月8日")
    ready(p)
    assert p.evaluate("sc.cutoff") == "2026-11-09"
    assert in_page(p, "200.00") and not in_page(p, "150.00")
    select(p, "gap")
    snap(p, "gap")
    assert in_page(p, "暂不可报")
    send(p, "只看实付金额")
    ready(p)
    assert "200.00" in p.locator(".mainK").inner_text()
    select(p, "demo")
    send(p, "查一下毛利润")
    assert "超出" in p.locator("#log").inner_text() or "无法" in p.locator("#log").inner_text()
    print("Cutoff change +30, missing data, paid only and unsupported OK")


def correction_and_report(p):
    select(p, "classic")
    send(p, "两种口径为什么差了20元")
    ready(p)
    assert in_page(p, "R1") and in_page(p, "R2")
    click(p, "[data-ref=R1]")
    assert "2026-10-31" in p.inner_text("#drawerBody")
    p.click("#drawer [data-close]")
    click(p, "[data-ref=R2]")
    assert "2026-11-03" in p.inner_text("#drawerBody")
    p.click("#drawer [data-close]")
    select(p, "demo")
    send(p, "对比两家门店上周的净收款，哪家下降最多？")
    ready(p)
    assert in_page(p, "3,959.00")
    # Keep the first response to a three-store query in flight while narrowing the scope.
    p.click("#edit")
    p.locator("#storeOptions input[value=S03]").check()
    delayed = []
    p.route("**/api/step", lambda route: delayed.append(route), times=1)
    with p.expect_request("**/api/step"):
        p.click("#filters .primary")
    assert p.evaluate("job.state === 'running' && sc.stores.length === 3")
    send(p, "改成只看第一家，重点分析退款")
    ready(p)
    with p.expect_request_finished(lambda req: req.url.endswith("/api/step")):
        delayed[0].continue_()
    p.wait_for_function("()=>job.state==='done' && rs.length===1")
    assert p.evaluate("sc.view=='refunds'&&sc.stores.join()=='S01'&&sc.start=='2026-11-23'")
    assert not in_page(p, "S02")
    send(p, "生成周报，退款分析提前")
    ready(p)
    assert p.locator("#reportBody h3").first.inner_text().startswith("S01")
    click(p, "[data-act=note]")
    p.fill("#reportNote", "抽查三笔退款是否跨周，核对交易流水。")
    click(p, "[data-act=saveNote]")
    click(p, "[data-act=adopt]")
    assert p.locator("[data-act=adopt]").is_disabled()
    snap(p, "weekly")
    with p.expect_download() as got:
        click(p, "[data-act=export]")
    path = artifacts / "qa-export.html"
    got.value.save_as(path)
    s = path.read_text(encoding="utf8")
    assert (
        "S02" not in s
        and "S03" not in s
        and "S01" in s
        and "抽查三笔" in s
        and "6,448.50" in s
        and "<script" not in s
        and "retail.study" not in s
        and "个人自测" not in s
    )
    page = p.context.new_page()
    page.goto(path.as_uri())
    assert "抽查三笔" in page.locator("body").inner_text()
    page.close()
    select(p, "demo")
    send(p, "上周销售扣掉退款还剩多少")
    click(p, "[data-basis=cash_net]")
    ready(p)
    assert p.evaluate("sc.metric") == "cash_net"
    print("Scope correction, late response, refunds and standalone report OK")
    p.reload()
    ready(p)


def mobile(p):
    for width in [390, 320, 768, 1024, 1280]:
        p.set_viewport_size({"width": width, "height": 820})
        p.click("#clear")
        ready(p)
        check_public_ui(p)
        check_width(p)
        if width == 390:
            snap(p, "mobile")
        p.click("#edit")
        check_width(p)
        p.click("#filters [data-close]")
        p.click("#openReport")
        check_width(p)
        select(p, "classic")
        check_width(p)
        if width == 390:
            snap(p, "mobile-bridge")
        select(p, "demo")
    print("Five widths OK")


with app_test() as (p, errors):
    try:
        ready(p)
        check_public_ui(p)
        snap(p, "overview")
        old = check_legacy_storage(p)
        select(p, "demo")  # Historical three-store regression fixture.
        overview(p)
        correction_and_report(p)
        mobile(p)
        assert p.evaluate("localStorage.length === 1")
        assert p.evaluate("localStorage.getItem('retail.study.v1')") == old
        print("Public UI and untouched legacy storage OK")
    finally:
        print("Errors:", errors)
        snap(p, "last-state")
    assert not errors
