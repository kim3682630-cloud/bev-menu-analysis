# bev-menu-analysis 🧋

> **饮品竞品菜单深度横评 AI Skill（v3.2 跨平台提速版）** · By **Eadan Lab**  
> 兼容 **Codex / Antigravity / Gemini / 豆包 / Claude** 等支持 `SKILL.md` 规范的 AI Agent · 纯 Python 标准库零依赖

将 1–5 份真实饮品菜单（微信小程序录屏、门店灯箱/立牌照、电子屏照片或 JSON），转化为**商品企划总监级别的深度横评报告**——不靠大模型心算、不搞空泛套话，直接落到**全量去重 SKU 明细、产品系列货架结构、5 档心理价格带分布、主卖爆款（Hero SKUs）、七大核心赛道同品交锋、三轨定价与客单抬升机制**，一键输出去 AI 感的杂志级静态 HTML 报告。

---

## 核心特性（v3.2 升级亮点）

- **单程「JSON-in → 成品 HTML-out」提速架构**：大模型只需输出紧凑 JSON（含可选 `report_blocks` 分析文案），调用脚本一次直出完整杂志级 HTML，省去手写/二次拼接 HTML 的 60% Token 耗时，彻底杜绝跨平台排版错乱与重复板块。
- **内置跨平台数据质检防呆（`data_quality_warnings`）**：
  - 自动去重同名同系列 SKU；
  - 自动检测跨品牌同名 SKU 的 `item_type` 口径冲突（例如同一款“固体杨枝甘露”在 A 家算饮品、B 家算甜品）；
  - 统一 2 位小数金额格式并配平门市/小程序让利差额，单价系列不再渲染为 `¥12–12`。
- **双 SVG 数据可视化（离线零依赖）**：
  - **排面结构堆叠条形图**：采用最大余数法保证合计恒为 **100%**，全系列自带图例说明，绝不截断系列名或隐藏窄色块；
  - **5 档心理价格带分布对比图**：直观呈现各品牌在 `<10` / `10–14` / `15–19` / `20–24` / `25+` 的饮品火力分布。
- **分级速度协议**：默认纯菜单实证「极速模式」（0 次联网），仅在需要财报/社媒口碑时触发「深度模式」（联网 ≤ 2 次合并查询）。
- **可选视角与角色透视**：默认客观中立横评，按需支持 `--focal`（代入自有品牌攻防）与 `--roles`（指定单/多/自定义角色透视，多卡自动平衡排版无留白）。

---

## 目录结构

```text
bev-menu-analysis/
├── README.md
├── LICENSE
├── SKILL.md                           # AI Agent 技能主指令（v3.2）
├── references/
│   └── menu-framework.md              # 商品企划五维框架、口径统一准则与单程渲染规范
├── scripts/
│   ├── analyze_menu.py                # 零依赖 Python 确定性统计、质检与双图 HTML 引擎
│   └── test_analyze_menu.py           # 单元测试（5 项全通过）
└── examples/
    └── multi-brand-benchmark.json     # 含完整 report_blocks 的三品牌实战示例
```

---

## 30 秒快速上手

### 1. 作为 AI Agent Skill 使用
将本仓库克隆到你的 Agent 技能目录（如 `.agents/skills/bev-menu-analysis`）：

```bash
git clone https://github.com/kim3682630-cloud/bev-menu-analysis.git
```

直接扔入菜单录屏或门店照片，并用自然语言调用：
- **默认极速客观横评**：`帮我把这三份菜单做个深度横评，对比系列架构、主卖产品和价格带。`
- **代入自有品牌**：`其中 A 品牌是我自己的门店菜单，以己方视角对比 B 和 C，告诉我哪里有威胁、先改什么。`
- **指定角色透视**：`用研发经理和运营总监两个视角分析这三份菜单，重点看原料复用和出杯复杂度。`

### 2. 独立运行统计脚本与测试（Python 3.8+，无需 `pip install`）

```bash
# 运行多品牌示例并单程生成完整杂志级 HTML 报告
python scripts/analyze_menu.py examples/multi-brand-benchmark.json --html report.html

# 仅执行数据口径与跨品牌一致性校验
python scripts/analyze_menu.py examples/multi-brand-benchmark.json --check

# 指定自有品牌视角 + 角色透视
python scripts/analyze_menu.py examples/multi-brand-benchmark.json --focal "沪上阿姨" --roles "研发,营销" --html focal-report.html

# 运行全部单元测试
python -m unittest discover -s scripts -p "test_*.py" -v
```

---

## 更多开源技能 · By Eadan Lab

- [`fruit-report`](https://github.com/kim3682630-cloud/fruit-report)：中国大陆水果应用研发报告 AI 技能（v4.0）
- 后续将陆续开源：**单杯成本核算**、**饮品配方翻车诊断**、**门店标准 SOP 生成**。

基于 [MIT License](LICENSE) 开源，欢迎饮品研发、商品企划与 AI 工程同行提 Issue / PR 交流。
