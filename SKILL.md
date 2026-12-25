---
name: bev-menu-analysis
description: >
  饮品竞品菜单专业深度横评技能（v3.2 跨平台提速版 · 商品企划级 + 可选视角/角色透视）。
  默认采用客观中立的多品牌横向对标视角（支持 2–5 家品牌，亦兼容单品牌深拆）；
  同时支持按需切换「自有品牌攻防视角（focal_brand）」与「指定角色透视（role_lens：研发/营销/运营/数据分析/老板或自定义角色）」。
  采用「单程 JSON-in → 成品 HTML-out」确定性渲染架构：内置零依赖 Python 统计与校验引擎（自动去重、自动校验跨品牌同名 SKU 口径一致性、自动生成 100% 合计货架图与 5 档心理价格带对比图），避免大模型手写/拼接 HTML 导致的排版错乱与耗时翻倍。
---

# Beverage Menu & Merchandising Deep-Dive Analysis (v3.2)
# 饮品菜单商品企划级深度横评技能（跨平台防呆 · 单程极速出图）

## 1. Purpose（定位与目标）
将 1 份或多份真实饮品菜单（小程序录屏、门店灯箱/立牌照、电子屏照片、外卖页或 JSON），转化为**可直接给老板、研发、商品企划团队阅读的杂志级静态 HTML 横评报告**——不靠心算、不搞空泛套话，直接落到**全量去重 SKU 明细、产品系列货架结构、心理价格带分布、主卖爆款（Hero SKUs）、七大核心赛道同品交锋、三轨真实定价与客单抬升机制**。

## 2. Two-Tier Speed Protocol（分级提速协议）
为显著缩短跨平台运行耗时，严格区分两种执行模式：
- **极速模式（默认 · 0 次联网检索）**：当用户仅上传菜单图片/录屏、未明确要求结合财报或社媒口碑时，直接跳过外部搜索，单轮批量提取全部品牌 SKU → 跑脚本一次生成终稿 HTML。
- **深度模式（按需 · 联网上限 ≤ 2 次合并查询）**：仅当用户明确要求“结合财报/小红书口碑/线上热度”或用于正式立项汇报时触发；必须将多品牌情报合并为 1–2 次精准检索，严禁逐个 SKU 搜网，并在文中强制标注 `[官方/财报]`、`[社媒/平台共识]`、`[菜单实证]`。

## 3. Optional Perspective & Role Lens（可选视角与角色透视）
本技能采用**“底层事实 100% 客观 + 顶层解读按需切换”**的双层架构：

| 设定项 | 默认值（未指定时） | 可选设定方式 | 触发后的报告变化 |
|---|---|---|---|
| **品牌视角 (`focal_brand`)** | `null`（客观中立横评） | 对话说明“A 是我自己品牌”，或传 `--focal "品牌名"` / JSON `"focal_brand"` | 底层数据保持客观；额外输出**己方 vs 各竞品均价差/SKU 差**，并在 `report_blocks.focal_strategy` 输出**直接威胁 / 可抄作业 / 可避坑项 / 30 天优先动作** |
| **角色视角 (`role_lens`)** | `[]`（统一商品企划口吻） | 对话指定单/多角色（如“研发+运营视角”），或传 `--roles "研发,运营"` / JSON `"role_lens"` | 在 `report_blocks.role_insights` 仅围绕指定角色输出落地抓手，**禁止强行凑齐未请求的角色** |

内置角色预设（亦支持任意自定义角色）：`研发`（`rd`）、`营销`（`marketing`）、`运营`（`operations`）、`数据分析`（`data`）、`老板/商品企划`（`founder`）。

## 4. Five Non-Negotiable Guardrails（五条跨平台防呆红线）
1. **单程渲染，严禁二次硬拼 HTML**：将菜单数据与分析文案（`executive_summary`、`battlegrounds`、`focal_strategy`、`role_insights`、`priority_actions`）一次性写入同一份 JSON 的 `report_blocks` 字段，调用 `scripts/analyze_menu.py <input.json> --html <output.html>` **一次生成完整 HTML 终稿**。禁止先跑脚本再手写插入重复板块（否则极易导致「角色透视」重名撞车与 CSS 破坏）。
2. **禁止心算**：所有总 SKU、饮品/非饮品拆分、系列占比（已内置最大余数法保证合计 100%）、三轨均价（统一保留 2 位小数并配平让利差额）与心理价格带，**必须**由 `scripts/analyze_menu.py` 计算。
3. **跨品牌同品 `item_type` 必须一致**：严格区分 `drink`、`dessert`、`snack`、`bottled`；**同一形态单品（如两家均有“固体杨枝甘露”“奶冻碗”“炖梨”）在不同品牌间必须使用完全一致的 `item_type`**。跑脚本后必须检查输出 JSON 中的 `data_quality_warnings`：若出现 `CROSS_BRAND_ITEM_TYPE_MISMATCH`，须先统一口径再出终稿。
4. **样本口径与非饮品主推透明化**：售罄 SKU 记 `sold_out: true` 剔除出在售均价；单屏/局部菜单必须在 `sample_scope` 显性声明边界；非饮品主卖爆款由脚本自动附品类角标（如 `甜品` / `烘焙/小食`），避免与饮品价格带混淆。
5. **去 AI 腔与全量落地**：每一条结论必须锚定到具体系列名、具体 SKU 名称与实付价格；禁止使用“赋能/抓手/心智占领/矩阵闭环”等空泛套话。

## 5. Compact Input JSON Schema & Workflow（紧凑输入与执行流）
```json
{
  "currency": "CNY",
  "focal_brand": null,
  "role_lens": ["研发", "营销"],
  "brands": [
    {
      "brand_name": "品牌A",
      "sample_scope": "常规门店完整小程序",
      "addons": [{"name": "珍珠", "price": 1}],
      "upgrades": [{"name": "换鲜奶", "price": 3}],
      "items": [
        {"name": "青橘柠檬水", "category": "果茶", "item_type": "drink", "price": 4.9, "store_price": 6.0, "coupon_price": 4.8, "tags": ["推荐"]}
      ]
    }
  ],
  "report_blocks": {
    "executive_summary": {"headline": "结论标题", "summary": "核心摘要", "callouts": ["要点1"]},
    "battlegrounds": [{"track": "经典鲜果茶", "comparison": "A ¥10.9 vs B ¥21.0", "verdict": "判断"}],
    "focal_strategy": {"threats": [], "copy_wins": [], "pitfalls": [], "actions_30d": []},
    "role_insights": [{"role": "研发视角", "summary": "一句话结论", "bullets": ["具体动作"]}],
    "priority_actions": [{"title": "动作名", "owner": "负责角色", "detail": "落地细节"}]
  }
}
```

```bash
# 单程生成完整杂志级 HTML（自动校验口径 + 绘制货架图与价格带图）
python scripts/analyze_menu.py <input.json> --html <output-report.html>

# 仅校验数据质量与跨品牌口径一致性（不写 HTML）
python scripts/analyze_menu.py <input.json> --check
```
