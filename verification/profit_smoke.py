"""Store economics, read-only what-if and multi-turn interaction tests on a disposable browser."""

import os
import tempfile
from pathlib import Path

from dialogue_smoke import amount, app_test, ask, contains, ready, select, state

work = (
    Path(os.getenv("RETAIL_QA_PICTURES") or tempfile.gettempdir())
    if os.getenv("RETAIL_QA_PICTURES")
    else None
)


def snap(p, key):
    if work:
        work.mkdir(exist_ok=True, parents=True)
        p.screenshot(path=str(work / (key + ".png")), full_page=True)


def check(p):
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")


def reply(p):
    return p.locator("#log .bubble").last.inner_text()


def submit(p, t):
    n = p.locator("#log .bubble.assistant").count()
    p.fill("#message", t)
    p.click("#send")
    p.wait_for_function(
        "n=>!requesting&&document.querySelectorAll('#log .bubble.assistant').length>n",
        arg=n,
        timeout=12000,
    )
    return reply(p)


def exercise(p, model):
    p.set_viewport_size({"width": 1440, "height": 980})
    assert state(p)["scope"]["dataset"] == "business"
    assert p.locator(".driver").count() == 3
    first = ask(p, model, "客单价变化是什么意思")
    for n in ["90.79", "91.92", "519.39"]:
        amount(first, n)
    contains(first, "贡献", "1.22%")
    second = ask(p, model, "这个数字升高或降低代表什么")
    contains(second, "客单价", "平均每单|每单花", "降低|减少|更少")
    snap(p, "ticket")
    contains(ask(p, model, "为什么下降了"), "单|实付")
    contains(ask(p, model, "哪家店下降最多"), "S01")
    p.locator('[data-store="S01"][data-effect=ticket]').click()
    assert "519.39" in reply(p) and "S01" in reply(p)
    s = submit(p, "如果提高10%会怎样")
    assert "模拟" in s and p.locator("#arg-ticket_pct").input_value() == "10", s
    assert state(p)["scope"]["stores"] == ["S01"]
    select(p, "demo")
    select(p, "business")
    s = submit(p, "如果我把房租从每月3000元谈到2500元，每个月能多赚多少？")
    assert "哪家店" in s, s
    p.locator('.askOptions [data-ask="S01"]').click()
    p.wait_for_function(
        "()=>document.querySelector('.trialResult strong')?.textContent.includes('610.20')"
    )
    assert state(p)["scope"]["stores"] == ["S01"]
    select(p, "demo")
    select(p, "business")
    q = submit(p, "S1一家店一周能让我赚多少钱")
    assert "493.54" in q and "6,394.00" in q and "3,588.20" in q, q
    assert "S02" not in p.inner_text("#content")
    check(p)
    snap(p, "profit")
    for proof in ["products", "costs", "returns"]:
        p.click('[data-proof="' + proof + '"]')
        assert p.locator("#drawerBody tbody tr").count() > 0
        if proof == "products":
            p.click(".lineProof summary")
            totals = p.locator(".lineProof tbody tr").evaluate_all(
                r"""rows=>[5,6].map(i=>rows.reduce((a,r)=>a+Math.round(
                    Number(r.cells[i].innerText.replace(/[^0-9.]/g,''))*100),0))"""
            )
            assert totals == [717500, 382400], totals
        p.click("#drawer [data-close]")
    s = submit(p, "如果我把房租从每月3000元谈到2500元，每个月能多赚多少？")
    assert "500.00" in s and "610.20" in s and "116.66" in s, s
    snap(p, "rent")
    p.fill("#arg-rent_yuan", "3000")
    p.wait_for_function(
        "()=>document.querySelector('.trialResult strong')?.textContent.includes('493.54')"
    )
    p.fill("#arg-ticket_pct", "10")
    p.fill("#arg-orders_pct", "-5")
    p.wait_for_function(
        "()=>document.querySelector('.trialResult strong')?.textContent.includes('623.70')"
    )
    p.click("[data-calc=reset]")
    p.wait_for_function(
        "()=>document.querySelector('.trialResult strong')?.textContent.includes('493.54')"
    )
    s = submit(p, "如果再招聘一名员工，每天至少要多卖多少钱才能覆盖工资？")
    assert "新增" in s and "持平" not in s and not p.locator(".trialResult").count(), s
    p.fill("#arg-staff_yuan", "3000")
    p.wait_for_function("()=>document.querySelector('#trialPreview').innerText.includes('274.29')")
    s = submit(p, "若新增一名员工，每月增加3000元人工，每天要多卖多少才能保本？")
    assert "274.29" in s, s
    p.click("[data-tab=profit]")
    assert "493.54" in p.inner_text(".mainK")
    s = submit(p, "五家店利润排名")
    assert state(p)["scope"]["stores"] == ["S01", "S02", "S03", "S04", "S05"]
    assert "239.84" in s and "2,471.23" in s and "S05" in s, s
    snap(p, "all-five")
    s = submit(p, "为什么S04的营业额还不错，但是赚得这么少？")
    assert "239.84" in s and "亏损" in s, s
    s = submit(p, "S01过去半年平均每周能赚多少")
    assert "182 天" in s and "平均每周" in s, s
    s = submit(p, "S1上周能赚多少钱")
    assert "493.54" in s, s
    p.click("#openReport")
    with p.expect_download() as d:
        p.click("[data-act=export]")
    html = d.value.path().read_text(encoding="utf8")
    assert "S02" not in html and "493.54" in html and "2,312.26" in html and "经营结余" in html
    for value in ("235.80", "3,824.00", "1,223.60", "700.00", "131.04", "58.84", "56.40", "142.38"):
        assert value in html, value
    if work:
        (work / "sample-profit.html").write_text(html, encoding="utf8")
    for w in [390, 320, 768, 1024, 1280]:
        p.set_viewport_size({"width": w, "height": 850})
        p.click("[data-tab=profit]")
        check(p)
        if w == 390:
            snap(p, "phone")
        p.click("[data-tab=scenario]")
        p.wait_for_selector(".trialResult")
        check(p)
    p.set_viewport_size({"width": 1440, "height": 980})
    p.click("#clear")
    ready(p)
    assert p.evaluate("sc.stores") == ["S01", "S02", "S03"]
    contains(submit(p, "客单价变化是什么意思"), "90.79", "91.92")
    contains(submit(p, "这个数字升高或降低代表什么"), "客单价", "降低|更少")
    p.locator('[data-store="S01"][data-effect=ticket]').click()
    assert "519.39" in reply(p)
    assert "493.54" in submit(p, "S1一家店一周能让我赚多少钱")
    assert "610.20" in submit(p, "月租改为2500元呢")
    p.click("[data-tab=profit]")
    assert "493.54" in p.inner_text(".mainK")
    assert p.evaluate("localStorage.length === 0")
    assert model.call_count == 0, model.call_count
    print(
        "Verified metric follow-ups, 5 stores, expenses, 182-day window, interactive scenarios, report, and 5 mobile/desktop widths."
    )


if __name__ == "__main__":
    with app_test() as (p, m):
        try:
            exercise(p, m)
        except Exception:
            snap(p, "failed-check")
            print("Failure state", p.locator("#log").inner_text()[-300:])
            raise
