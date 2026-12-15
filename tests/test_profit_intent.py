"""Pure local intent regression cases; neither a database nor a model is needed."""

from unittest import TestCase, main

from app.profit_intent import parse


class ProfitIntentTest(TestCase):
    def test_statement(self):
        for topic, messages in {
            "balance": [
                "S1一家店一周能让我赚多少钱",
                "一周赚多少",
                "经营结余是多少",
                "S02扣除所有成本后还能赚多少",
            ],
            "gross": ["上周毛利是多少", "门店毛利润"],
            "margin": ["门店毛利率多少"],
            "rent": ["房租呢", "上周的月租多少钱"],
            "labor": ["查一下工资", "人工支出"],
            "utilities": ["水电费多少钱"],
            "marketing": ["广告费和营销费多少"],
            "platform": ["平台手续费"],
            "delivery": ["包装配送费多少"],
            "cogs": ["进货成本是多少", "已售商品成本"],
            "expenses": ["运营费用", "经营支出多少"],
            "cost": ["总成本是多少", "成本明细"],
            "rank": ["哪家最赚钱", "哪家赚得多", "五店对比收益", "5家门店的盈利排名"],
            "why": ["为什么S04亏损", "为什么营业额不错却赚得这么少？"],
            "advice": [
                "如果我准备开第四家店，参考现有三家店，应该重点关注哪些成本？",
                "新开一家店应该关注什么",
            ],
            "products": ["商品明细", "查询商品进货价", "按品类看销售金额"],
            "weekly": ["平均每周赚多少钱", "周均收益"],
            "average": ["平均每家店能赚多少钱", "店均经营结余是多少？"],
        }.items():
            for q in messages:
                with self.subTest(q=q):
                    self.assertEqual(parse(q)["reply"], topic)

    def test_definitions(self):
        for q in (
            "什么是利润",
            "净利润是什么意思",
            "怎么计算毛利润",
            "毛利率怎么算",
            "房租怎么分摊",
            "商品成本是什么意思",
        ):
            with self.subTest(q=q):
                result = parse(q)
                self.assertEqual(result["reply"], "definition")
                self.assertTrue(result["message"])

    def test_cost_and_expense_are_different(self):
        for field in ("期间费用", "运营费用", "经营费用"):
            text = parse(f"{field}是什么意思")["message"]
            for label in ("房租", "人工", "水电", "营销", "平台", "包装配送", "不含已售商品成本"):
                self.assertIn(label, text)
        self.assertNotEqual(text, parse("总成本是什么意思")["message"])
        self.assertEqual(parse("S01 月租改为2500元")["scenario"], {"rent_yuan": 2500})
        self.assertEqual(
            parse("如果我把房租从每月3000元谈到2500元，每个月能多赚多少")["scenario"],
            {"rent_yuan": 2500},
        )

    def test_leave_unrelated_intents_alone(self):
        for q in (
            "当期净收款是多少",
            "净收款和净额有什么区别",
            "扣除退款是在什么基础上扣的",
            "销售扣掉退款还剩多少钱",
            "什么时候改成本周了",
            "改成本月",
            "改成本期",
            "改成本周的客单价",
            "改为上周订单量",
            "切换到S03",
            "近四周实付趋势",
            "毛利率放在报告第一项",
            "删除周报中的成本明细",
            "调整备注：工资上涨",
            "这个数字升高或降低代表什么",
            "客单价变化是什么意思",
            "只保留第一家",
            "生成经营周报",
        ):
            with self.subTest(q=q):
                self.assertIsNone(parse(q))

    def test_trial(self):
        for q, expected in [
            ("客单价增加10%，单量少5%", {"ticket_pct": 10, "orders_pct": -5}),
            ("订单量-5%与客单价+10%", {"ticket_pct": 10, "orders_pct": -5}),
            (
                "如果客单价提高 10%，但是订单数量下降 5%，还值得吗？",
                {"ticket_pct": 10, "orders_pct": -5},
            ),
            ("月租降到2500", {"rent_yuan": 2500}),
            ("假设房租改成2,500.50元，每月新增人工3200元", {"rent_yuan": 2500.5, "staff_yuan": 3200}),
            (
                "S1房租改为2500，工资增加3000，客单价涨5.5%，订单数下跌8%",
                {"rent_yuan": 2500, "staff_yuan": 3000, "ticket_pct": 5.5, "orders_pct": -8},
            ),
            ("如果增加一名员工，月薪4000，怎么算保本？", {"staff_yuan": 4000}),
            ("工资增加500元", {"staff_yuan": 500}),
            ("新增月人工3000", {"staff_yuan": 3000}),
            ("客单价-100%，订单量提高500%", {"ticket_pct": -100, "orders_pct": 500}),
            ("客单价提高百分之10", {"ticket_pct": 10}),
            ("月租为0", {"rent_yuan": 0}),
            ("情景试算", {}),
        ]:
            with self.subTest(q=q):
                result = parse(q)
                self.assertEqual(result["reply"], "scenario")
                self.assertEqual(result["scenario"], expected)

    def test_monthly_rent_transition(self):
        for q in (
            "如果我把房租从每月 3,000 元谈到 2,500 元，每个月能多赚多少？",
            "月租从3000降到2500",
            "租金由3千元到2.5千元",
            "房租从3000减到2500",
        ):
            with self.subTest(q=q):
                self.assertEqual(
                    parse(q),
                    dict(reply="scenario", scenario=dict(rent_yuan=2500), from_rent_yuan=3000),
                )

    def test_do_not_guess_wages(self):
        result = parse("如果再招聘一名员工，每天至少要多卖多少钱才能覆盖工资？")
        self.assertEqual(result["reply"], "scenario")
        self.assertEqual(result["scenario"], {})
        self.assertIn("工资", result["message"])

    def test_reject_out_of_bounds_and_ambiguous(self):
        for q in (
            "房租下降500元",
            "如果房租降低10%",
            "房租改为-5元",
            "员工工资降低500",
            "如果工资增加2000000元",
            "如果月租是0.001元",
            "订单量减101%",
            "客单价+501%",
            "订单量-100.01%",
            "客单价+1.333%",
            "客单价下降+20%",
            "订单量提高-20%",
            "如果提高10%会怎么样",
            "客单价提高10%和订单量降低5元",
            "客单价提高10%、退款率下降2%",
            "月租调至1.5.5元",
            "客单价提高10%或20%",
            "试算房租降到2500，再把水电费减少10%",
            "增加5名员工，每人月薪3500元",
            "每周工资增加500",
            "如果月租为1e3元",
            "改成月租2500元/年",
        ):
            with self.subTest(q=q):
                self.assertEqual(parse(q)["reply"], "clarify")


if __name__ == "__main__":
    main()
