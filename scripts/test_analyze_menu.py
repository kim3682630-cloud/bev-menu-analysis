#!/usr/bin/env python3
"""Unit tests for bev-menu-analysis v3.2 merchandising benchmark, QA checks & single-pass HTML engine."""

import unittest
from analyze_menu import (
    MenuAnalysisError,
    _fmt_price_range,
    _largest_remainder_pct,
    analyze_menu,
    render_html_dashboard,
)


class TestAnalyzeMenuV32(unittest.TestCase):
    def test_single_brand_triple_pricing_series_and_hero_skus(self):
        payload = {
            "brand_name": "古茗测试",
            "sample_scope": "常规完整小程序",
            "channel_type": "常规门店",
            "addons": [{"name": "珍珠", "price": 1}, {"name": "布蕾多多", "price": 6}],
            "upgrades": [{"name": "换鲜奶", "price": 3}],
            "items": [
                {"name": "青橘柠檬水", "category": "果茶·真果肉", "item_type": "drink", "price": 4.9, "store_price": 6.0, "coupon_price": 4.8},
                {"name": "云岭茉莉", "category": "原叶·鲜奶茶", "item_type": "drink", "price": 13.0, "store_price": 15.0, "coupon_price": 9.9, "tags": ["年度销量第一", "0植脂末"]},
                {"name": "猫山王榴莲椰椰", "category": "果茶·真果肉", "item_type": "drink", "sold_out": True},
                {"name": "蒲烧鳗鱼饭团", "category": "烘焙·小食", "item_type": "snack", "price": 5.9, "store_price": 5.9, "tags": ["热烤烘焙", "推荐"]},
            ],
        }
        res = analyze_menu(payload)
        self.assertEqual(res["mode"], "single_brand")
        ov = res["overview"]
        self.assertEqual(ov["total_skus"], 4)
        self.assertEqual(ov["active_drink_skus"], 2)
        self.assertEqual(ov["sold_out_skus"], 1)
        self.assertEqual(ov["avg_price"], 8.95)
        self.assertEqual(ov["store_avg_price"], 10.5)
        self.assertEqual(ov["avg_mp_discount"], 1.55)
        html_doc = render_html_dashboard(res)
        self.assertIn("¥8.95", html_doc)
        self.assertIn("烘焙/小食", html_doc)

    def test_formatting_parity_and_100_pct_sum(self):
        self.assertEqual(_fmt_price_range(12.0, 12.0), "¥12")
        self.assertEqual(_fmt_price_range(11.9, 11.9), "¥11.9")
        self.assertEqual(_fmt_price_range(7.9, 17.0), "¥7.9–17")
        pcts = _largest_remainder_pct([8, 7, 7, 6, 6, 15])
        self.assertEqual(sum(pcts), 100)

    def test_cross_brand_item_type_mismatch_and_dedup_warnings(self):
        payload = {
            "brands": [
                {
                    "brand_name": "沪上阿姨",
                    "items": [
                        {"name": "固体杨枝甘露", "category": "真果果茶", "item_type": "drink", "price": 21.0, "store_price": 23.0},
                        {"name": "固体杨枝甘露", "category": "真果果茶", "item_type": "drink", "price": 21.0, "store_price": 23.0},
                        {"name": "羽衣甘蓝纤体瓶", "category": "超级食物", "item_type": "drink", "price": 15.9, "store_price": 18.0, "tags": ["推荐"]},
                    ],
                },
                {
                    "brand_name": "茶百道",
                    "items": [
                        {"name": "美式咖啡", "category": "现磨咖啡", "item_type": "drink", "price": 13.6, "store_price": 16.52},
                        {"name": "固体杨枝甘露", "category": "多料甜品", "item_type": "dessert", "price": 21.0, "store_price": 22.0, "tags": ["新品"]},
                    ],
                },
            ]
        }
        res = analyze_menu(payload)
        codes = [w["code"] for w in res["data_quality_warnings"]]
        self.assertIn("DUPLICATE_SKU_REMOVED", codes)
        self.assertIn("CROSS_BRAND_ITEM_TYPE_MISMATCH", codes)
        cbd = res["brands"][1]["overview"]
        self.assertEqual(cbd["avg_mp_discount"], round(cbd["store_avg_price"] - cbd["avg_price"], 2))
        html_doc = render_html_dashboard(res)
        self.assertIn("¥13.60", html_doc)
        self.assertIn("口径校验提醒", html_doc)
        self.assertIn("心理价格带分布", html_doc)

    def test_single_pass_report_blocks_no_duplicate_roles(self):
        payload = {
            "focal_brand": "沪上阿姨",
            "role_lens": ["rd", "营销", "运营", "数据分析", "老板"],
            "report_blocks": {
                "executive_summary": {
                    "headline": "结论先行：双轨打法分化",
                    "summary": "两家均价接近但货架结构截然不同。",
                    "callouts": ["沪上阿姨多品类全覆盖", "茶百道咖啡占比高"],
                },
                "battlegrounds": [
                    {"track": "杨枝甘露", "comparison": "两家同价 ¥21", "verdict": "需统一甜品/饮品口径"}
                ],
                "role_insights": [
                    {"role": "研发视角", "summary": "复用果茶底料", "bullets": ["聚焦 3 款高频鲜果"]},
                    {"role": "营销视角", "summary": "强化 9.9 引流钩子", "bullets": ["突出 0 植脂末"]},
                    {"role": "运营视角", "summary": "控制小料复杂度", "bullets": ["精简低频小料"]},
                    {"role": "数据分析视角", "summary": "紧盯 10–14 元主力带", "bullets": ["补齐空白价位"]},
                    {"role": "老板/商品企划视角", "summary": "优化单店坪效", "bullets": ["严控 SKU 总数"]},
                ],
                "priority_actions": [
                    {"title": "统一价格带梯度", "owner": "商品企划", "detail": "补齐 10–14 元高频复购款"}
                ],
            },
            "brands": [
                {
                    "brand_name": "古茗",
                    "items": [{"name": "青橘柠檬水", "category": "果茶", "item_type": "drink", "price": 4.9, "store_price": 6.0}],
                },
                {
                    "brand_name": "沪上阿姨",
                    "items": [{"name": "羽衣甘蓝纤体瓶", "category": "超级食物", "item_type": "drink", "price": 15.9, "store_price": 18.0, "tags": ["推荐"]}],
                },
            ],
        }
        res = analyze_menu(payload)
        html_doc = render_html_dashboard(res)
        self.assertIn("角色深度透视", html_doc)
        self.assertNotIn("指定角色关注维度", html_doc)
        self.assertIn("balanced-grid two-col", html_doc)
        self.assertIn("优先动作清单", html_doc)
        self.assertNotIn("<script", html_doc.lower())

    def test_invalid_item_type_raises(self):
        with self.assertRaises(MenuAnalysisError):
            analyze_menu({"brand_name": "X", "items": [{"name": "A", "item_type": "bad", "price": 10}]})


if __name__ == "__main__":
    unittest.main()
