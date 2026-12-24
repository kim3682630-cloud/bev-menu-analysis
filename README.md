# bev-menu-analysis 🧋

> **饮品竞品菜单深度横评 AI Skill（v3.1 定稿版）** · By **Eadan Lab**  
> 兼容 **Codex / Antigravity / Gemini** 等支持 `SKILL.md` 规范的 AI Agent · 纯 Python 标准库零依赖

将 1–5 份真实饮品菜单（微信小程序录屏、门店灯箱/立牌照、电子屏照片或 JSON），转化为**商品企划总监级别的深度横评报告**——不靠大模型心算、不搞空泛套话，直接落到**全量去重 SKU 明细、产品系列货架结构、主卖爆款（Hero SKUs）、七大核心赛道同品交锋、三轨定价（券后/小程序/门市）与客单抬升机制**，一键输出去 AI 感的杂志级静态 HTML 报告。

---

## 核心特性（v3.1）

- **底层数据 100% 确定性计算**：内置零依赖 `scripts/analyze_menu.py`，自动区分 `drink / dessert / snack / bottled`，自动剔除 `sold_out` 售罄项，精准输出系列占比、三轨均价、小程序让利、心理价格带与跨品牌差值。
- **可选视角与角色透视**：
  - **默认模式**：客观中立的商品企划横评（不预设己方品牌、不强拆角色）。
  - **代入自有品牌（`--focal`）**：指定己方品牌，自动算出己方 vs 各竞品均价差与 SKU 差，输出攻防策略。
  - **指定角色透视（`--roles`）**：支持单选、多选或自定义角色（内置 `研发` / `营销` / `运营` / `数据分析` / `老板/商品企划`，亦支持自定义如 `加盟商` / `采购`）。
- **杂志化静态 HTML 输出**：采用 `DM Sans + 思源黑体` 字体方案、非对称大标题 + 锚点数字、全宽货架占比 SVG 与克制留白，零 JavaScript、离线可打开。

---

## 目录结构

```text
bev-menu-analysis/
├── README.md
├── LICENSE
├── SKILL.md                           # AI Agent 技能主指令（v3.1）
├── references/
│   └── menu-framework.md              # 商品企划五维框架、7 大赛道与角色透视映射
├── scripts/
│   ├── analyze_menu.py                # 零依赖 Python 确定性统计 + 杂志级 HTML 引擎
│   └── test_analyze_menu.py           # 单元测试（4 项全通过）
└── examples/
    └── multi-brand-benchmark.json     # 多品牌实战示例数据
```

---

## 30 秒快速上手

### 1. 作为 AI Agent Skill 使用
将本仓库克隆到你的 Agent 技能目录（如 `.agents/skills/bev-menu-analysis`）：

```bash
git clone https://github.com/kim3682630-cloud/bev-menu-analysis.git
```

在 Codex / Antigravity / Gemini 中直接扔入菜单录屏或门店照片，并用自然语言调用：
- **默认客观横评**：`帮我把这三份菜单做个深度横评，对比系列架构、主卖产品和价格带。`
- **代入自有品牌**：`其中 A 品牌是我自己的门店菜单，以己方视角对比 B 和 C，告诉我哪里有威胁、先改什么。`
- **指定角色透视**：`用研发经理和运营总监两个视角分析这三份菜单，重点看原料复用和出杯复杂度。`

### 2. 独立运行统计脚本与测试（Python 3.8+，无需 `pip install`）

```bash
# 运行多品牌示例并生成杂志级 HTML 报告
python scripts/analyze_menu.py examples/multi-brand-benchmark.json --html report.html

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
