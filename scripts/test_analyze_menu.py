#!/usr/bin/env python3
"""Unit tests for bev-menu-analysis v3.1 merchandising benchmark & perspective engine."""

import unittest
from analyze_menu import MenuAnalysisError, analyze_menu, render_html_dashboard


class TestAnalyzeMenuV31(unittest.TestCase):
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
                {"name": "蒲烧鳗鱼饭团", "category": "烘焙·小食", "item_type": "snack", "price": 5.9, "store_price": 5.9, "tags": ["热烤烘焙"]},
            ],
        }
        res = analyze_menu(payload)
        self.assertEqual(res["mode"], "single_brand")
        self.assertEqual(res["perspective"]["role_lens"], [])
        ov = res["overview"]
        self.assertEqual(ov["total_skus"], 4)
        self.assertEqual(ov["active_drink_skus"], 2)
        self.assertEqual(ov["sold_out_skus"], 1)
        self.assertEqual(ov["avg_price"], 8.95)
        self.assertEqual(ov["coupon_avg_price"], 7.35)
        self.assertEqual(ov["store_avg_price"], 10.5)
        self.assertTrue(ov["has_coupon_pricing"])
        self.assertEqual(ov["hero_sku_count"], 1)
        self.assertEqual(res["hero_skus"][0]["name"], "云岭茉莉")
        self.assertEqual(len(res["series_architecture"]), 3)

    def test_multi_brand_objective_benchmark_and_html(self):
        payload = {
            "brands": [
                {
                    "brand_name": "古茗",
                    "items": [
                        {"name": "固体杨枝甘露", "category": "果茶·真果肉", "item_type": "drink", "price": 10.9, "store_price": 13.0, "tags": ["经典人气王"]},
                        {"name": "美式咖啡", "category": "咖啡·现磨", "item_type": "drink", "price": 8.9, "store_price": 11.0, "coupon_price": 8.8},
                    ],
                },
                {
                    "brand_name": "沪上阿姨",
                    "items": [
                        {"name": "固体杨枝甘露", "category": "真果果茶", "item_type": "drink", "price": 21.0, "store_price": 23.0},
                        {"name": "羽衣甘蓝纤体瓶", "category": "超级食物", "item_type": "drink", "price": 15.9, "store_price": 18.0, "tags": ["推荐"]},
                    ],
                },
            ]
        }
        res = analyze_menu(payload)
        self.assertEqual(res["mode"], "multi_brand")
        self.assertIsNone(res["focal_brand"])
        self.assertEqual(res["perspective"]["mode_label"], "客观中立 · 商品企划横评")
        self.assertEqual(res["cross_brand_comparison"]["lowest_avg_price_brand"], "古茗")
        html_doc = render_html_dashboard(res)
        self.assertIn("排面结构", html_doc)
        self.assertIn("全量去重 SKU 完整索引", html_doc)
        self.assertNotIn("<script", html_doc.lower())

    def test_focal_brand_and_role_lens_perspective(self):
        payload = {
            "focal_brand": "沪上阿姨",
            "role_lens": ["rd", "营销", "加盟商"],
            "brands": [
                {
                    "brand_name": "古茗",
                    "items": [
                        {"name": "青橘柠檬水", "category": "果茶", "item_type": "drink", "price": 4.9, "store_price": 6.0},
                    ],
                },
                {
                    "brand_name": "沪上阿姨",
                    "items": [
                        {"name": "羽衣甘蓝纤体瓶", "category": "超级食物", "item_type": "drink", "price": 15.9, "store_price": 18.0, "tags": ["推荐"]},
                    ],
                },
            ],
        }
        res = analyze_menu(payload)
        self.assertEqual(res["focal_brand"], "沪上阿姨")
        self.assertEqual(res["perspective"]["role_lens"], ["研发", "营销", "加盟商"])
        self.assertIn("己方视角：沪上阿姨", res["perspective"]["mode_label"])
        self.assertEqual(len(res["cross_brand_comparison"]["focal_deltas"]), 1)
        self.assertEqual(res["cross_brand_comparison"]["focal_deltas"][0]["avg_price_diff"], 11.0)
        html_doc = render_html_dashboard(res)
        self.assertIn("己方视角：沪上阿姨", html_doc)
        self.assertIn("指定角色透视", html_doc)
        self.assertIn("研发", html_doc)
        self.assertIn("加盟商", html_doc)

    def test_invalid_item_type_raises(self):
        with self.assertRaises(MenuAnalysisError):
            analyze_menu({"brand_name": "X", "items": [{"name": "A", "item_type": "bad", "price": 10}]})


if __name__ == "__main__":
    unittest.main()
