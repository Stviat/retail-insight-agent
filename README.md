# Retail Insight Agent · 零售经营分析

**五家店里，订单净额最高的那家，为什么一周亏了 239.84 元？**

用中文比较门店、查到每笔跨周退款，再试算租金变化对经营结余的影响。工作台用 FastAPI 和 DuckDB 在本机核算金额，可选接入 DeepSeek 解析复杂提问。内置五家门店的半年合成账本，无需 API Key 即可复现下方演示。

[快速开始](#快速开始) · [跟着一周的账查到底](#跟着一周的账查到底) · [工作原理](#工作原理) · [测试与复现](#测试与复现) · [MIT 许可证](LICENSE)

![经营概览，左侧为中文提问区，右侧展示三家门店本周与上周的收款趋势和变动拆解](docs/images/overview.png)

## 快速开始

使用 Python 3.12。在 Windows PowerShell 中运行以下命令。

```powershell
git clone https://github.com/Stviat/retail-insight-agent.git
cd retail-insight-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_studio.py --local
```

<details>
<summary>macOS / Linux 命令</summary>

```bash
git clone https://github.com/Stviat/retail-insight-agent.git
cd retail-insight-agent
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_studio.py --local
```

</details>

浏览器会打开[本地工作台](http://127.0.0.1:8769/)。首次查询时自动生成账本。端口被占用时可追加 `--port 8770`，在终端按 `Ctrl+C` 停止服务。Windows 安装依赖后也可以双击 `启动经营分析.cmd`。

<details>
<summary>可选接入 DeepSeek</summary>

重新启动时把 `--local` 换成 `--prompt`，在终端隐藏输入密钥。也可预先设置环境变量 `DEEPSEEK_API_KEY`，启动时省略这两个选项。不要把密钥写入源码或聊天框。

常用指标解释、账本核算、试算和导出在本机完成。启用模型后，复杂问题的规划请求会发送本轮问题与当前筛选条件，每次提交最多调用一次模型，可能产生费用。程序不会自动附上交易明细。请勿在提问中输入敏感信息。

</details>

## 跟着一周的账查到底

保留默认的「五店经营」账本。示例周为 **2026 年 11 月 23 日至 29 日**，退款观察到 12 月 6 日。以下截图来自同一次本地运行。

### 1. 比较五家店

> 五家店利润排名

S02 的经营结余最高，达到 2,471.23 元。S04 的订单净额有 22,217.00 元，在五家店中排第一，经营结余却排在最后。

![五店按经营结余排序，S04 排在末位](docs/images/stores.png)

### 2. 查 S04 的费用

> 为什么 S04 的营业额还不错，但是赚得这么少？

看「从实付到结余」和「费用构成」。S04 的商品毛利为 6,321.60 元，期间费用为 6,561.44 元，两者相差 **239.84 元**。房租是最大支出，可以继续按天核对。

![S04 毛利、费用构成和亏损金额](docs/images/costs.png)

### 3. 换一家店，核对单周结余

> S1 一家店一周能让我赚多少钱

助手将 S1 定位到 S01，日期沿用上一轮。订单净额 6,394.00 元，减去商品销售成本 3,588.20 元、期间费用 2,312.26 元，估算经营结余为 **493.54 元**。

![S01 从顾客实付到经营结余的计算过程](docs/images/profit.png)

### 4. 查清两种净额为什么差了 54.50 元

点击 **口径核对**。当期净收款按退款发生日扣款，订单净额把退款计回原订单的支付日。下表只列影响差额的六笔退款，正负贡献相加得到 54.50 元。

![S01 的当期净收款 6,448.50 元与订单净额 6,394.00 元逐笔对照](docs/images/refunds.png)

### 5. 追到原订单

点第一笔退款编号 `R-S01-1121-13`。原单于 11 月 21 日支付 87 元，11 月 23 日退了 43.50 元。退款发生在本周，原订单属于上周，因此这笔款只扣减本周净收款。

![退款详情中的原订单、实付金额、退款日和差额贡献](docs/images/order.png)

### 6. 试算降租能多留多少钱

关闭明细，继续问。

> 月租改为 2500 元呢

原月租 3,000 元，整月节省 500 元。按自然日分摊，这一周少支出 116.66 元，模拟结余升到 **610.20 元**。也可以调整客单价、订单量和新增人工。

![原账本与调整月租后的结果并排显示](docs/images/scenario.png)

### 7. 生成周报

点右上角 **生成周报**，通过 **编辑待核事项** 记下要核对的退款和租约。报告仍使用原账本的 **493.54 元**，试算结果只在假设分析中展示。

![生成周报后显示原账本的经营结余和成本明细](docs/images/report.png)

### 8. 导出并复核

点击 **导出报告**，在浏览器中打开下载的 HTML。文件包含筛选范围、算法口径、交易明细和备注，可离线查看或打印为 PDF。分享前请检查明细和备注。

![下载后独立打开的 HTML 周报，含经营摘要与六项费用](docs/images/export.png)

## 工作原理

| 环节 | 实现 |
| --- | --- |
| 理解追问 | [指标上下文](studio/metric-focus.js) 和 [页面问答](studio/page-help.js) 关联最近选择的指标、日期或退款。切换账本后清空旧选择。 |
| 确认范围 | [任务规划](app/planner.py) 先识别本地可处理的请求，必要时由模型选择工具。门店、日期和口径由 [FastAPI 接口](app/workbench.py) 校验。条件有歧义时保留上一份结果并追问。 |
| 核算与溯源 | [账本查询](app/metric_query.py) 通过预定义的只读 SQL 访问 DuckDB，金额以整数分计算。缺少必需批次就暂停相关汇总，模型没有执行任意 SQL 的入口。 |
| 试算与交付 | [经营核算](app/profitability.py) 从原账本重算假设，浏览器仅用原始查询结果[组织报告](studio/views.js)。 |

「五店经营」包含 182 天、13,681 笔支付、1,003 笔退款和 31,570 行商品明细。还可切换到「三店收退」「跨周退款」「批次漏传」，分别验证不含成本的账本、不同退款归属和数据缺失。

**计算边界**　样例假定全额退款时商品可重新入库，部分退款只补偿差价。经营结余未计税费和折旧。试算按设定比例调整收入和部分成本，没有预测客流或需求。详见[口径与已知限制](docs/calculations.md)。

## 测试与复现

激活虚拟环境后运行以下命令。Python 测试用临时合成账本，指标追问测试需要 Node.js。浏览器测试另需 Playwright 和 Chromium。

```bash
python -m unittest discover -s tests -q
node verification/metric-focus.test.cjs
```

<details>
<summary>在隔离浏览器中回放查询、连续追问、试算和导出</summary>

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python verification/ui_smoke.py
python verification/dialogue_smoke.py
python verification/profit_smoke.py
```

也可以把 `CHROME_PATH` 指向已有的 Chrome 可执行文件，省去下载 Chromium 的步骤。浏览器脚本使用临时目录，不需要真实密钥。

</details>

[测试范围与模型调用样例](docs/verification.md) · [Python 测试](tests) · [浏览器脚本](verification)

## 许可证

本项目采用 [MIT License](LICENSE)。Copyright © 2026 Stviat.
