#!/usr/bin/env python3
"""Deterministic beverage menu & merchandising benchmark engine (v3.2, zero external deps)."""

import argparse
import html
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple


class MenuAnalysisError(ValueError):
    """Raised when input menu JSON violates schema or business rules."""


VALID_ITEM_TYPES = {"drink", "dessert", "snack", "bottled"}
ITEM_TYPE_LABELS = {
    "drink": "饮品",
    "dessert": "甜品",
    "snack": "烘焙/小食",
    "bottled": "瓶装/零售",
}
HERO_TAG_KEYWORDS = ("推荐", "新品", "招牌", "爆款", "爆", "主推", "销量第一", "人气", "首创", "必喝", "断货王")

ROLE_ALIAS_MAP = {
    "rd": "研发",
    "r&d": "研发",
    "研发": "研发",
    "marketing": "营销",
    "营销": "营销",
    "operations": "运营",
    "ops": "运营",
    "运营": "运营",
    "data": "数据分析",
    "analytics": "数据分析",
    "数据分析": "数据分析",
    "founder": "老板/商品企划",
    "merchandising": "老板/商品企划",
    "老板": "老板/商品企划",
    "商品企划": "老板/商品企划",
}

ROLE_FOCUS_GUIDE = {
    "研发": "母料系列化复用率（一料多品）、SKU 冗余清理、冷链/热烤设备负荷与风味差异化壁垒。",
    "营销": "10 元以下流量钩子、主推爆款命名与卖点表达（0 植脂末/产地名茶/SOE）、券后补贴心理学。",
    "运营": "门店出杯动线复杂度、售罄预警信号、小料阶梯与升级项客单拉升、早/午/晚全时段填充。",
    "数据分析": "心理价格带拥挤度与空白带套利、门市/小程序/券后三轨价差结构与各系列 SKU 占比。",
    "老板/商品企划": "单店盈利模型、品类护城河与扩张天花板、结合公开财报开闭店/营销费率评估菜单健康度。",
}


def _fmt_money(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"¥{val:.2f}"


def _fmt_price(val: Optional[float]) -> str:
    if val is None:
        return "—"
    if abs(val - round(val)) < 1e-6:
        return f"¥{int(round(val))}"
    return f"¥{val:.1f}"


def _fmt_price_range(lo: Optional[float], hi: Optional[float]) -> str:
    if lo is None or hi is None:
        return "—"
    if abs(lo - hi) < 1e-6:
        return _fmt_price(lo)
    return f"{_fmt_price(lo)}–{_fmt_price(hi)[1:]}"


def _largest_remainder_pct(counts: List[int]) -> List[int]:
    """Round integer counts into integer percentages guaranteed to sum to 100."""
    total = sum(counts)
    if total <= 0:
        return [0 for _ in counts]
    exact = [c / total * 100.0 for c in counts]
    floors = [int(math.floor(x)) for x in exact]
    remainder = 100 - sum(floors)
    order = sorted(range(len(counts)), key=lambda i: (exact[i] - floors[i], counts[i]), reverse=True)
    for i in order[:remainder]:
        floors[i] += 1
    return floors


def _normalize_role_lens(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        items = [x.strip() for x in raw.replace("、", ",").replace("，", ",").split(",") if x.strip()]
    elif isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        return []
    normalized: List[str] = []
    for r in items:
        mapped = ROLE_ALIAS_MAP.get(r.lower(), ROLE_ALIAS_MAP.get(r, r))
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized


def _build_perspective(focal_brand: Optional[str], role_lens: List[str]) -> Dict[str, Any]:
    parts = [f"己方视角：{focal_brand}"] if focal_brand else ["客观中立 · 商品企划横评"]
    if role_lens:
        parts.append("角色透视：" + " / ".join(role_lens))
    return {
        "focal_brand": focal_brand,
        "role_lens": role_lens,
        "mode_label": " ｜ ".join(parts),
    }


def _compute_price_bands(prices: List[float], mode: str, step: float) -> List[Dict[str, Any]]:
    if not prices:
        return []
    total = len(prices)
    if mode == "industry":
        buckets = [
            ("<10", lambda p: p < 10.0),
            ("10-14", lambda p: 10.0 <= p < 15.0),
            ("15-19", lambda p: 15.0 <= p < 20.0),
            ("20-24", lambda p: 20.0 <= p < 25.0),
            ("25+", lambda p: p >= 25.0),
        ]
        counts = [sum(1 for p in prices if pred(p)) for _, pred in buckets]
        return [
            {"band": label, "sku_count": cnt, "share_pct": round(cnt / total * 100.0, 1)}
            for (label, _), cnt in zip(buckets, counts)
        ]
    lo = math.floor(min(prices) / step) * step
    hi = math.ceil(max(prices) / step) * step
    out = []
    cur = lo
    while cur <= hi:
        nxt = cur + step
        cnt = sum(1 for p in prices if cur <= p < nxt)
        out.append({"band": f"{cur:g}-{nxt:g}", "sku_count": cnt, "share_pct": round(cnt / total * 100.0, 1)})
        cur = nxt
    return out


def analyze_single_brand(
    brand_payload: Dict[str, Any],
    currency: str,
    price_band_mode: str,
    band_step: float,
    gap_threshold: float,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    brand_name = str(brand_payload.get("brand_name") or "未命名品牌").strip()
    sample_scope = str(brand_payload.get("sample_scope") or "常规门店菜单").strip()
    channel_type = str(brand_payload.get("channel_type") or "常规门店").strip()
    items_raw = brand_payload.get("items")
    if not isinstance(items_raw, list) or len(items_raw) == 0:
        raise MenuAnalysisError(f"Brand '{brand_name}' must contain a non-empty 'items' list.")

    warnings: List[Dict[str, Any]] = []
    type_counts: Counter = Counter()
    series_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    active_drinks: List[Dict[str, Any]] = []
    sold_out_items: List[Dict[str, Any]] = []
    hero_skus: List[Dict[str, Any]] = []
    seen_keys = set()
    deduped_items = 0

    for raw in items_raw:
        if not isinstance(raw, dict) or not raw.get("name"):
            raise MenuAnalysisError(f"Invalid item entry in brand '{brand_name}'.")
        name = str(raw["name"]).strip()
        cat = str(raw.get("category") or raw.get("series") or "未分类").strip()
        dedup_key = (name, cat)
        if dedup_key in seen_keys:
            deduped_items += 1
            continue
        seen_keys.add(dedup_key)

        itype = str(raw.get("item_type", "drink")).strip().lower()
        if itype not in VALID_ITEM_TYPES:
            raise MenuAnalysisError(f"Invalid item_type '{itype}' for '{name}'. Allowed: {sorted(VALID_ITEM_TYPES)}")
        sold_out = bool(raw.get("sold_out", False))
        tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()]
        raw_price = raw.get("price") if raw.get("price") is not None else raw.get("mp_price")
        price = float(raw_price) if raw_price is not None else None
        store_price = float(raw["store_price"]) if raw.get("store_price") is not None else price
        coupon_price = float(raw["coupon_price"]) if raw.get("coupon_price") is not None else price

        item_norm = {
            "name": name,
            "series": cat,
            "item_type": itype,
            "price": price,
            "store_price": store_price,
            "coupon_price": coupon_price,
            "sold_out": sold_out,
            "tags": tags,
        }
        type_counts[itype] += 1
        series_map[cat].append(item_norm)
        if sold_out:
            sold_out_items.append(item_norm)
        elif itype == "drink" and price is not None:
            active_drinks.append(item_norm)

        if any(any(kw in t for kw in HERO_TAG_KEYWORDS) for t in tags):
            hero_skus.append(item_norm)

    if deduped_items > 0:
        warnings.append({
            "code": "DUPLICATE_SKU_REMOVED",
            "brand": brand_name,
            "message": f"{brand_name} 自动去重 {deduped_items} 条同名同系列重复 SKU。",
        })

    if not active_drinks:
        raise MenuAnalysisError(f"Brand '{brand_name}' has no active priced drink SKUs.")

    total_skus = sum(type_counts.values())
    mp_prices = [x["price"] for x in active_drinks]
    store_prices = [x["store_price"] for x in active_drinks if x["store_price"] is not None]
    coupon_prices = [x["coupon_price"] for x in active_drinks if x["coupon_price"] is not None]
    discounts = [round(x["store_price"] - x["price"], 2) for x in active_drinks if x["store_price"] is not None]
    has_dual_pricing = any(d > 0 for d in discounts)
    has_coupon_pricing = any(x["coupon_price"] is not None and x["coupon_price"] < x["price"] for x in active_drinks)

    avg_price = round(statistics.mean(mp_prices), 2)
    store_avg_price = round(statistics.mean(store_prices), 2)
    coupon_avg_price = round(statistics.mean(coupon_prices), 2)
    avg_mp_discount = (
        round(store_avg_price - avg_price, 2)
        if len(store_prices) == len(mp_prices)
        else round(statistics.mean(discounts), 2)
    )

    series_breakdown = []
    for s_name, s_items in series_map.items():
        s_prices = [x["price"] for x in s_items if not x["sold_out"] and x["price"] is not None]
        series_breakdown.append({
            "series": s_name,
            "sku_count": len(s_items),
            "share_pct": round(len(s_items) / total_skus * 100.0, 1),
            "avg_price": round(statistics.mean(s_prices), 2) if s_prices else None,
            "min_price": min(s_prices) if s_prices else None,
            "max_price": max(s_prices) if s_prices else None,
            "skus": s_items,
        })
    series_breakdown.sort(key=lambda x: (-x["sku_count"], x["series"]))

    sorted_p = sorted(set(mp_prices))
    price_gaps = []
    for a, b in zip(sorted_p, sorted_p[1:]):
        if round(b - a, 2) >= gap_threshold:
            price_gaps.append({"from": a, "to": b, "gap": round(b - a, 2)})

    addons = brand_payload.get("addons") or []
    upgrades = brand_payload.get("upgrades") or []
    upsell_economics = {
        "addon_count": len(addons),
        "upgrade_count": len(upgrades),
        "addons": addons,
        "upgrades": upgrades,
    }

    brand_intel = brand_payload.get("brand_intel") or {}

    return (
        {
            "brand_name": brand_name,
            "currency": currency,
            "sample_scope": sample_scope,
            "channel_type": channel_type,
            "overview": {
                "total_skus": total_skus,
                "active_drink_skus": len(active_drinks),
                "sold_out_skus": len(sold_out_items),
                "item_type_breakdown": dict(type_counts),
                "series_count": len(series_breakdown),
                "hero_sku_count": len(hero_skus),
                "min_price": round(min(mp_prices), 2),
                "max_price": round(max(mp_prices), 2),
                "avg_price": avg_price,
                "median_price": round(statistics.median(mp_prices), 2),
                "store_avg_price": store_avg_price,
                "coupon_avg_price": coupon_avg_price,
                "has_dual_pricing": has_dual_pricing,
                "has_coupon_pricing": has_coupon_pricing,
                "avg_mp_discount": avg_mp_discount,
                "max_mp_discount": round(max(discounts), 2),
            },
            "series_architecture": series_breakdown,
            "hero_skus": hero_skus,
            "price_bands": _compute_price_bands(mp_prices, price_band_mode, band_step),
            "price_gaps": price_gaps,
            "upsell_economics": upsell_economics,
            "brand_intel": brand_intel if isinstance(brand_intel, dict) else {},
        },
        warnings,
    )


def _check_cross_brand_item_type_consistency(brand_results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect when the same SKU name is classified into different item_types across brands."""
    sku_types: Dict[str, Dict[str, str]] = defaultdict(dict)
    for br in brand_results:
        bname = br["brand_name"]
        for s in br["series_architecture"]:
            for item in s["skus"]:
                sku_types[item["name"]][bname] = item["item_type"]
    warnings: List[Dict[str, Any]] = []
    for sku_name, brand_map in sorted(sku_types.items()):
        if len(set(brand_map.values())) > 1:
            detail = "、".join(f"{b}={t}" for b, t in brand_map.items())
            warnings.append({
                "code": "CROSS_BRAND_ITEM_TYPE_MISMATCH",
                "sku_name": sku_name,
                "brands": brand_map,
                "message": f"同名 SKU「{sku_name}」在跨品牌间 item_type 口径不一致（{detail}），请统一后再出终稿。",
            })
    return warnings


def analyze_menu(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise MenuAnalysisError("Input payload must be a JSON object.")

    currency = payload.get("currency", "CNY")
    price_band_mode = payload.get("price_band_mode", "industry")
    band_step = float(payload.get("price_band_step", 4.0))
    gap_threshold = float(payload.get("gap_threshold", 3.0))
    role_lens = _normalize_role_lens(payload.get("role_lens"))
    report_blocks = payload.get("report_blocks") if isinstance(payload.get("report_blocks"), dict) else {}
    if price_band_mode not in ("industry", "custom"):
        raise MenuAnalysisError("price_band_mode must be 'industry' or 'custom'.")
    if band_step <= 0:
        raise MenuAnalysisError("price_band_step must be positive.")

    if "brands" not in payload:
        single, warnings = analyze_single_brand(payload, currency, price_band_mode, band_step, gap_threshold)
        single["mode"] = "single_brand"
        single["focal_brand"] = payload.get("focal_brand") or single["brand_name"]
        single["perspective"] = _build_perspective(single["focal_brand"], role_lens)
        single["data_quality_warnings"] = warnings
        single["report_blocks"] = report_blocks
        return single

    brands_raw = payload.get("brands", [])
    if not isinstance(brands_raw, list) or len(brands_raw) == 0:
        raise MenuAnalysisError("'brands' must be a non-empty list.")

    focal_brand = payload.get("focal_brand") or None
    brand_results: List[Dict[str, Any]] = []
    all_warnings: List[Dict[str, Any]] = []
    for b in brands_raw:
        res_b, w_b = analyze_single_brand(b, currency, price_band_mode, band_step, gap_threshold)
        brand_results.append(res_b)
        all_warnings.extend(w_b)

    if len(brand_results) == 1:
        res = brand_results[0]
        res["mode"] = "single_brand"
        res["focal_brand"] = focal_brand or res["brand_name"]
        res["perspective"] = _build_perspective(res["focal_brand"], role_lens)
        res["data_quality_warnings"] = all_warnings
        res["report_blocks"] = report_blocks
        return res

    all_warnings.extend(_check_cross_brand_item_type_consistency(brand_results))

    band_labels = [b["band"] for b in brand_results[0]["price_bands"]] if price_band_mode == "industry" else []
    band_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {}
    crowded_bands: List[str] = []
    shared_gap_bands: List[str] = []

    for label in band_labels:
        band_matrix[label] = {}
        counts, shares = [], []
        for br in brand_results:
            matched = next((x for x in br["price_bands"] if x["band"] == label), None)
            cnt = matched["sku_count"] if matched else 0
            sh = matched["share_pct"] if matched else 0.0
            band_matrix[label][br["brand_name"]] = {"sku_count": cnt, "share_pct": sh}
            counts.append(cnt)
            shares.append(sh)
        if all(s >= 20.0 for s in shares):
            crowded_bands.append(label)
        if all(c <= 1 for c in counts):
            shared_gap_bands.append(label)

    focal_deltas: List[Dict[str, Any]] = []
    if focal_brand:
        focal_obj = next((b for b in brand_results if b["brand_name"] == focal_brand), None)
        if focal_obj:
            for comp in brand_results:
                if comp["brand_name"] == focal_brand:
                    continue
                focal_deltas.append({
                    "competitor": comp["brand_name"],
                    "avg_price_diff": round(focal_obj["overview"]["avg_price"] - comp["overview"]["avg_price"], 2),
                    "sku_count_diff": focal_obj["overview"]["total_skus"] - comp["overview"]["total_skus"],
                })

    has_any_intel = any(bool(br.get("brand_intel")) for br in brand_results)

    return {
        "mode": "multi_brand",
        "focal_brand": focal_brand,
        "perspective": _build_perspective(focal_brand, role_lens),
        "currency": currency,
        "brand_count": len(brand_results),
        "intel_mode": "online_moderate" if has_any_intel else "offline_menu_only",
        "brands": brand_results,
        "data_quality_warnings": all_warnings,
        "report_blocks": report_blocks,
        "cross_brand_comparison": {
            "price_band_matrix": band_matrix,
            "crowded_bands": crowded_bands,
            "shared_gap_bands": shared_gap_bands,
            "lowest_avg_price_brand": min(brand_results, key=lambda x: x["overview"]["avg_price"])["brand_name"],
            "highest_avg_price_brand": max(brand_results, key=lambda x: x["overview"]["avg_price"])["brand_name"],
            "widest_menu_brand": max(brand_results, key=lambda x: x["overview"]["total_skus"])["brand_name"],
            "focal_deltas": focal_deltas,
        },
    }


def _esc(val: Any) -> str:
    return html.escape(str(val))


def _render_price_band_svg(brands: List[Dict[str, Any]], brand_colors: Dict[str, str]) -> str:
    """Render a clean grouped vertical bar chart SVG for the 5 industry price bands."""
    if not brands or not brands[0].get("price_bands"):
        return ""
    band_labels = [b["band"] for b in brands[0]["price_bands"]]
    band_display = {"<10": "¥10以下", "10-14": "¥10–14", "15-19": "¥15–19", "20-24": "¥20–24", "25+": "¥25+"}
    n_bands = len(band_labels)
    n_brands = len(brands)
    max_pct = max(
        (x["share_pct"] for br in brands for x in br["price_bands"]),
        default=50.0,
    )
    y_max = max(40.0, math.ceil(max_pct / 10.0) * 10.0 + 10.0)

    chart_l, chart_r, chart_t, chart_b = 54.0, 820.0, 38.0, 212.0
    chart_w = chart_r - chart_l
    chart_h = chart_b - chart_t
    group_w = chart_w / max(n_bands, 1)
    bar_gap = 6.0
    bar_w = min(44.0, (group_w * 0.68 - bar_gap * (n_brands - 1)) / max(n_brands, 1))

    parts: List[str] = []
    lx = chart_l
    for br in brands:
        col = brand_colors[br["brand_name"]]
        parts.append(
            f'<rect x="{lx:.1f}" y="8" width="10" height="10" rx="2" fill="{col}"/>'
            f'<text x="{lx+15:.1f}" y="17" font-size="12" font-weight="600" fill="#44403C">{_esc(br["brand_name"])}</text>'
        )
        lx += max(72.0, len(br["brand_name"]) * 14.0 + 34.0)

    for tick in range(0, int(y_max) + 1, 20):
        y = chart_b - (tick / y_max) * chart_h
        parts.append(
            f'<line x1="{chart_l}" y1="{y:.1f}" x2="{chart_r}" y2="{y:.1f}" stroke="#E5DFD6" stroke-width="1"/>'
            f'<text x="{chart_l-8}" y="{y+4:.1f}" font-size="11" fill="#6B655E" text-anchor="end">{tick}%</text>'
        )

    for gi, bl in enumerate(band_labels):
        gx = chart_l + gi * group_w
        total_bars_w = n_brands * bar_w + (n_brands - 1) * bar_gap
        start_x = gx + (group_w - total_bars_w) / 2.0
        for bi, br in enumerate(brands):
            matched = next((x for x in br["price_bands"] if x["band"] == bl), None)
            pct = matched["share_pct"] if matched else 0.0
            cnt = matched["sku_count"] if matched else 0
            bh = (pct / y_max) * chart_h
            bx = start_x + bi * (bar_w + bar_gap)
            by = chart_b - bh
            col = brand_colors[br["brand_name"]]
            parts.append(
                f'<g><title>{_esc(br["brand_name"])} · {band_display.get(bl, bl)}: {cnt} 款 ({pct:.1f}%)</title>'
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{max(bh, 1.5):.1f}" rx="3" fill="{col}"/>'
            )
            if cnt > 0:
                parts.append(
                    f'<text x="{bx + bar_w/2:.1f}" y="{max(by - 5, chart_t - 2):.1f}" font-size="11" font-weight="700" fill="#1C1917" text-anchor="middle">{pct:.0f}%</text>'
                )
            parts.append("</g>")
        parts.append(
            f'<text x="{gx + group_w/2:.1f}" y="{chart_b + 20:.1f}" font-size="12.5" font-weight="600" fill="#44403C" text-anchor="middle">{_esc(band_display.get(bl, bl))}</text>'
        )

    return (
        '<svg class="chart" viewBox="0 0 840 248">'
        '<g font-family="DM Sans,Source Han Sans SC,Noto Sans SC,PingFang SC,Microsoft YaHei,sans-serif">'
        + "".join(parts)
        + "</g></svg>"
    )


def _render_report_blocks(result: Dict[str, Any]) -> str:
    """Render optional structured narrative blocks (single-pass JSON-to-HTML, zero duplication)."""
    blocks = result.get("report_blocks") or {}
    persp = result.get("perspective") or {}
    focal = persp.get("focal_brand")
    roles = persp.get("role_lens") or []
    chunks: List[str] = []

    exec_sum = blocks.get("executive_summary")
    if isinstance(exec_sum, dict) and (exec_sum.get("headline") or exec_sum.get("summary")):
        title = exec_sum.get("headline") or "核心结论"
        summary = exec_sum.get("summary") or ""
        callouts = exec_sum.get("callouts") or []
        callout_html = ""
        if callouts:
            items = "".join(f"<li>{_esc(c)}</li>" for c in callouts)
            callout_html = f"<ul class='clean-list'>{items}</ul>"
        chunks.append(
            f"<section class='sec'><h2>{_esc(title)}</h2>"
            + (f"<p class='lead-p'>{_esc(summary)}</p>" if summary else "")
            + callout_html
            + "</section>"
        )

    battlegrounds = blocks.get("battlegrounds")
    if isinstance(battlegrounds, list) and battlegrounds:
        rows = ""
        for bg in battlegrounds:
            if not isinstance(bg, dict):
                continue
            rows += (
                f"<tr><td class='track-cell'><strong>{_esc(bg.get('track', ''))}</strong></td>"
                f"<td>{_esc(bg.get('comparison', ''))}</td>"
                f"<td>{_esc(bg.get('verdict', ''))}</td></tr>"
            )
        chunks.append(
            "<section class='sec'><h2>核心赛道正面交锋</h2>"
            "<div class='table-wrap'><table><thead><tr><th>对标赛道</th><th>代表 SKU 与价差实证</th><th>企划判断</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )

    if result.get("mode") == "multi_brand" and focal:
        deltas = result.get("cross_brand_comparison", {}).get("focal_deltas", [])
        strat = blocks.get("focal_strategy") if isinstance(blocks.get("focal_strategy"), dict) else {}
        delta_html = ""
        if deltas:
            rows = ""
            for d in deltas:
                p_sign = "+" if d["avg_price_diff"] > 0 else ""
                s_sign = "+" if d["sku_count_diff"] > 0 else ""
                rows += (
                    f"<tr><td><strong>对比 {_esc(d['competitor'])}</strong></td>"
                    f"<td class='num'>{p_sign}{_fmt_money(d['avg_price_diff'])}</td>"
                    f"<td class='num'>{s_sign}{d['sku_count_diff']} SKU</td></tr>"
                )
            delta_html = (
                "<div class='table-wrap'><table><thead><tr><th>对标竞品</th><th>己方均价差（正=我方偏贵）</th><th>己方 SKU 差</th></tr></thead>"
                f"<tbody>{rows}</tbody></table></div>"
            )
        strat_html = ""
        if strat:
            cards = []
            for key, label in [("threats", "直接威胁"), ("copy_wins", "可抄作业"), ("pitfalls", "可避坑项"), ("actions_30d", "30 天优先动作")]:
                vals = strat.get(key) or []
                if vals:
                    lis = "".join(f"<li>{_esc(v)}</li>" for v in vals)
                    cards.append(f"<div class='role-card'><div class='trio-sub'>{label}</div><ul class='clean-list'>{lis}</ul></div>")
            if cards:
                strat_html = f"<div class='balanced-grid'>{''.join(cards)}</div>"
        if delta_html or strat_html:
            chunks.append(
                f"<section class='sec'><h2>己方视角（{_esc(focal)}）：核心差值与攻防坐标</h2>"
                f"{delta_html}{strat_html}</section>"
            )

    role_insights = blocks.get("role_insights")
    if isinstance(role_insights, list) and role_insights:
        cards = []
        for ri in role_insights:
            if not isinstance(ri, dict):
                continue
            rname = str(ri.get("role") or "专项视角").strip()
            rsum = str(ri.get("summary") or "").strip()
            bullets = ri.get("bullets") or []
            lis = "".join(f"<li>{_esc(b)}</li>" for b in bullets)
            cards.append(
                f"<div class='role-card'><div class='trio-sub'>{_esc(rname)}</div>"
                + (f"<p class='role-sum'>{_esc(rsum)}</p>" if rsum else "")
                + (f"<ul class='clean-list'>{lis}</ul>" if lis else "")
                + "</div>"
            )
        if cards:
            grid_cls = "balanced-grid two-col" if len(cards) in (2, 4, 5) else "balanced-grid"
            chunks.append(
                f"<section class='sec'><h2>角色深度透视（{_esc(' / '.join(roles) if roles else f'{len(cards)} 角色')}）</h2>"
                f"<div class='{grid_cls}'>{''.join(cards)}</div></section>"
            )
    elif roles:
        guide_items = "".join(
            f"<li><strong>{_esc(r)}：</strong>{_esc(ROLE_FOCUS_GUIDE.get(r, '结合全量 SKU 架构、价格带与主卖单品输出专属落地动作。'))}</li>"
            for r in roles
        )
        chunks.append(
            f"<section class='sec'><h2>指定角色关注维度（{_esc(' / '.join(roles))}）</h2>"
            f"<ul class='clean-list'>{guide_items}</ul></section>"
        )

    actions = blocks.get("priority_actions")
    if isinstance(actions, list) and actions:
        rows = ""
        for idx, act in enumerate(actions, 1):
            if isinstance(act, str):
                rows += f"<tr><td class='num'><strong>0{idx}</strong></td><td colspan='2'>{_esc(act)}</td></tr>"
            elif isinstance(act, dict):
                rows += (
                    f"<tr><td class='num'><strong>0{idx}</strong></td>"
                    f"<td class='track-cell'><strong>{_esc(act.get('title', ''))}</strong>"
                    + (f"<div class='dim'>{_esc(act.get('owner', ''))}</div>" if act.get("owner") else "")
                    + f"</td><td>{_esc(act.get('detail', ''))}</td></tr>"
                )
        chunks.append(
            "<section class='sec'><h2>优先动作清单</h2>"
            "<div class='table-wrap'><table><thead><tr><th>序号</th><th>动作主题</th><th>执行抓手与依据</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )

    return "".join(chunks)


def render_html_dashboard(result: Dict[str, Any]) -> str:
    """Render a zero-JS, editorial magazine-style offline static HTML benchmark report (v3.2)."""
    is_multi = result.get("mode") == "multi_brand"
    brands = result["brands"] if is_multi else [result]
    names_joined = " · ".join(b["brand_name"] for b in brands)
    doc_title = f"{names_joined} — 菜单商品企划横评"

    palette = ["#1B5E54", "#C26D27", "#365B7D", "#7C3AED", "#9F1239"]
    brand_colors = {b["brand_name"]: palette[i % len(palette)] for i, b in enumerate(brands)}

    avgs = [b["overview"]["avg_price"] for b in brands]
    spread = round(max(avgs) - min(avgs), 2) if len(avgs) >= 2 else 0.0
    total_all_skus = sum(b["overview"]["total_skus"] for b in brands)
    sku_split = " / ".join(str(b["overview"]["total_skus"]) for b in brands)

    exec_sum = (result.get("report_blocks") or {}).get("executive_summary") or {}
    custom_h1 = exec_sum.get("page_title") if isinstance(exec_sum, dict) else None
    headline = custom_h1 or (
        f"均价只差 ¥{spread:.2f}，{names_joined} 的菜单逻辑有何不同？"
        if is_multi else f"{names_joined} 菜单结构、价格带与主卖单品拆解"
    )
    anchor_val = f"¥{spread:.2f}" if is_multi else _fmt_money(brands[0]["overview"]["avg_price"])
    anchor_cap = (
        f"参与对比的 {len(brands)} 个品牌在售饮品小程序日常均价落在 {_fmt_money(min(avgs))}–{_fmt_money(max(avgs))} 区间。"
        if is_multi else f"全店在售现制饮品小程序日常均价（中位数 {_fmt_money(brands[0]['overview']['median_price'])}）。"
    )

    fact_cols = ""
    for b in brands:
        ov = b["overview"]
        up = b["upsell_economics"]
        c = brand_colors[b["brand_name"]]
        sub_note = (
            f"券后 {_fmt_money(ov['coupon_avg_price'])}"
            if ov["has_coupon_pricing"]
            else f"小程序让利 -{_fmt_money(ov['avg_mp_discount'])}"
        )
        fact_cols += f"""
        <div class="fact-col">
          <h3>{_esc(b['brand_name'])} · {_esc(b['sample_scope'])}</h3>
          <div class="fact-big">{_fmt_money(ov['avg_price'])} <span style="color:{c}">{sub_note}</span></div>
          <p>{ov['total_skus']} 款去重 SKU（{ov['series_count']} 系列 · 在售饮品 {ov['active_drink_skus']}），饮品价格带 {_fmt_price_range(ov['min_price'], ov['max_price'])}，配置 {up['addon_count']} 种小料与 {up['upgrade_count']} 项升级。</p>
        </div>"""

    seg_colors = ["#1B5E54", "#2D8A7B", "#C26D27", "#365B7D", "#5E8B52", "#9A9288"]
    shelf_blocks = []
    for b in brands:
        top_series = b["series_architecture"][:5]
        rest_count = sum(s["sku_count"] for s in b["series_architecture"][5:])
        seg_defs = [(s["series"], s["sku_count"], seg_colors[i % 5]) for i, s in enumerate(top_series)]
        if rest_count > 0:
            seg_defs.append(("其余系列", rest_count, "#9A9288"))
        int_pcts = _largest_remainder_pct([c for _, c, _ in seg_defs])
        total_b = b["overview"]["total_skus"]

        cx, total_w = 0.0, 840.0
        svg_parts = []
        legend_parts = []
        for (lbl, cnt, col), ipct in zip(seg_defs, int_pcts):
            exact_pct = round(cnt / total_b * 100.0, 1)
            w = total_w * (cnt / total_b)
            tcol = "#FFFFFF"
            svg_parts.append(
                f'<g class="seg"><title>{_esc(b["brand_name"])} · {_esc(lbl)}: {cnt} 款 ({exact_pct:.1f}%)</title>'
                f'<rect x="{cx:.1f}" y="0" width="{max(w - 2, 2):.1f}" height="32" rx="3" fill="{col}"/>'
            )
            if w >= 105:
                svg_parts.append(
                    f'<text x="{cx + w/2:.1f}" y="20" font-size="12" font-weight="600" fill="{tcol}" text-anchor="middle">{_esc(lbl)} {ipct}%</text>'
                )
            elif w >= 42:
                svg_parts.append(
                    f'<text x="{cx + w/2:.1f}" y="20" font-size="11.5" font-weight="600" fill="{tcol}" text-anchor="middle">{ipct}%</text>'
                )
            svg_parts.append("</g>")
            cx += w
            legend_parts.append(
                f"<span class='leg-item'><i class='leg-dot' style='background:{col}'></i>"
                f"{_esc(lbl)} <strong>{ipct}%</strong><span class='dim'>({cnt}款)</span></span>"
            )
        shelf_blocks.append(
            f"<div class='shelf-row'>"
            f"<div class='shelf-head'><strong>{_esc(b['brand_name'])}</strong><span class='dim'>{total_b} SKU · {b['overview']['series_count']} 系列（合计 100%）</span></div>"
            f"<svg class='chart shelf-svg' viewBox='0 0 840 32'><g font-family='DM Sans,Source Han Sans SC,Noto Sans SC,PingFang SC,Microsoft YaHei,sans-serif'>{''.join(svg_parts)}</g></svg>"
            f"<div class='leg-wrap'>{''.join(legend_parts)}</div>"
            f"</div>"
        )

    price_band_svg = _render_price_band_svg(brands, brand_colors)

    overview_rows = ""
    for b in brands:
        ov = b["overview"]
        up = b["upsell_economics"]
        c = brand_colors[b["brand_name"]]
        coupon_txt = f"（券后 {_fmt_money(ov['coupon_avg_price'])}）" if ov["has_coupon_pricing"] else ""
        overview_rows += f"""
        <tr>
          <td class="track-cell"><strong>{_esc(b['brand_name'])}</strong><div class="dim">{_esc(b['sample_scope'])}</div></td>
          <td class="num">{ov['total_skus']} 款（{ov['series_count']} 系列）</td>
          <td class="num" style="color:{c};font-weight:700">{_fmt_money(ov['avg_price'])}{coupon_txt}</td>
          <td class="num">{_fmt_money(ov['store_avg_price'])}（让利 -{_fmt_money(ov['avg_mp_discount'])}）</td>
          <td class="num">{_fmt_price_range(ov['min_price'], ov['max_price'])}</td>
          <td class="num">{up['addon_count']} 小料 / {up['upgrade_count']} 升级</td>
        </tr>"""

    hero_cols = ""
    for b in brands:
        c = brand_colors[b["brand_name"]]
        lis_parts = []
        for h in b["hero_skus"][:6]:
            type_badge = (
                f"<span class='type-pill'>{_esc(ITEM_TYPE_LABELS.get(h['item_type'], h['item_type']))}</span>"
                if h["item_type"] != "drink"
                else ""
            )
            tag_suffix = " · " + "/".join(h["tags"][:2]) if h["tags"] else ""
            lis_parts.append(
                f"<li><div class='sku-top'><span><strong>{_esc(h['name'])}</strong>{type_badge}</span>"
                f"<span class='sku-price' style='color:{c}'>{_fmt_price(h['price'])}</span></div>"
                f"<span class='dim'>{_esc(h['series'])}{_esc(tag_suffix)}</span></li>"
            )
        lis = "".join(lis_parts) or "<li class='dim'>菜单未标主推标签（建议补充推荐/招牌标签）</li>"
        hero_cols += f"<div class='trio-col'><div class='trio-sub' style='color:{c}'>{_esc(b['brand_name'])} · 主卖王牌</div><ul class='hero-list'>{lis}</ul></div>"

    appendix_cols = ""
    for b in brands:
        grps = ""
        for s in b["series_architecture"]:
            item_spans = " / ".join(
                f"<span class='sku-item'>{_esc(x['name'])}<span class='sku-p'>({_fmt_price(x['price'])}{'·售罄' if x['sold_out'] else ''})</span></span>"
                for x in s["skus"]
            )
            p_rng = _fmt_price_range(s["min_price"], s["max_price"])
            grps += f"<div class='arch-grp'><div class='arch-head'><span>{_esc(s['series'])}</span><span class='arch-meta'>{s['sku_count']} 款 · {p_rng}</span></div><p class='arch-items'>{item_spans}</p></div>"
        up = b["upsell_economics"]
        addon_txt = " / ".join(
            f"{a.get('name', '')}({_fmt_price(a.get('price'))})" if isinstance(a, dict) else str(a)
            for a in up["addons"]
        )
        upgrade_txt = " / ".join(
            f"{u.get('name', '')}({_fmt_price(u.get('price'))})" if isinstance(u, dict) else str(u)
            for u in up["upgrades"]
        )
        upsell_footer = ""
        if addon_txt or upgrade_txt:
            upsell_footer = (
                "<div class='arch-grp upsell-box'>"
                + (f"<div class='dim'><strong>小料（{up['addon_count']}）：</strong>{_esc(addon_txt)}</div>" if addon_txt else "")
                + (f"<div class='dim'><strong>升级项（{up['upgrade_count']}）：</strong>{_esc(upgrade_txt)}</div>" if upgrade_txt else "")
                + "</div>"
            )
        appendix_cols += f"<div class='archive-col'><h3>{_esc(b['brand_name'])} · {b['overview']['total_skus']} SKU</h3>{grps}{upsell_footer}</div>"

    warnings = result.get("data_quality_warnings") or []
    warn_banner = ""
    if warnings:
        w_items = "".join(f"<li>{_esc(w['message'])}</li>" for w in warnings)
        warn_banner = f"<div class='warn-box'><strong>口径校验提醒</strong><ul>{w_items}</ul></div>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(doc_title)}</title>
<style>
:root {{
  --paper:#FFFFFF; --band:#F6F3EE; --ink:#1C1917; --ink2:#44403C; --mute:#6B655E;
  --hair:#E5DFD6; --accent:#1B5E54; --accent-text:#144A42;
  --font-sans:"DM Sans","Source Han Sans SC","Source Han Sans CN","Noto Sans CJK SC","Noto Sans SC","思源黑体","PingFang SC","Microsoft YaHei","Hiragino Sans GB",system-ui,-apple-system,sans-serif;
  --pad-x:clamp(24px,7.5vw,108px);
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; padding:52px var(--pad-x) 88px; font-family:var(--font-sans); color:var(--ink); background:var(--paper); line-height:1.7; font-variant-numeric:tabular-nums; -webkit-font-smoothing:antialiased; }}
main {{ max-width:1080px; margin:0 auto; }}
.hero {{ display:grid; grid-template-columns:minmax(0,1.65fr) minmax(220px,0.95fr); gap:24px 52px; align-items:end; padding-bottom:32px; border-bottom:1.5px solid var(--ink); }}
h1 {{ font-size:clamp(30px,4vw,44px); font-weight:800; line-height:1.18; letter-spacing:-0.022em; margin:0 0 14px; text-wrap:pretty; word-break:keep-all; overflow-wrap:break-word; }}
.deck {{ color:var(--ink2); font-size:16.5px; margin:0; max-width:54ch; }}
.hero-anchor {{ border-left:1px solid var(--hair); padding-left:24px; }}
.anchor-num {{ font-size:clamp(40px,4.8vw,56px); font-weight:800; line-height:1.02; letter-spacing:-0.03em; color:var(--accent); margin:0 0 6px; }}
.anchor-cap {{ font-size:13.5px; color:var(--ink2); margin:0 0 10px; line-height:1.55; }}
.anchor-meta {{ font-size:12px; color:var(--mute); padding-top:8px; border-top:1px solid var(--hair); }}
.warn-box {{ margin-top:20px; padding:12px 16px; background:#FEF3C7; border-left:3px solid #D97706; font-size:13px; color:#78350F; }}
.warn-box ul {{ margin:6px 0 0; padding-left:18px; }}
.fact-strip {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:28px; padding:24px 0 28px; border-bottom:1px solid var(--hair); }}
.fact-col {{ display:flex; flex-direction:column; }}
.fact-col h3 {{ font-size:13.5px; font-weight:700; color:var(--mute); margin:0 0 8px; min-height:2.8em; line-height:1.4; }}
.fact-big {{ font-size:25px; font-weight:800; letter-spacing:-0.02em; line-height:1.2; margin-bottom:6px; white-space:nowrap; }}
.fact-big span {{ font-size:13.5px; font-weight:600; margin-left:6px; }}
.fact-col p {{ font-size:13.5px; color:var(--ink2); margin:0; line-height:1.6; }}
section.sec {{ margin-top:58px; }}
h2 {{ font-size:clamp(21px,2.3vw,27px); font-weight:800; line-height:1.26; letter-spacing:-0.018em; margin:0 0 14px; text-wrap:pretty; }}
.lead-p {{ font-size:15px; color:var(--ink2); margin:0 0 14px; max-width:74ch; }}
.dim {{ font-size:12.5px; color:var(--mute); }}
.shelf-row {{ margin-top:20px; padding-bottom:16px; border-bottom:1px solid var(--hair); }}
.shelf-row:last-child {{ border-bottom:none; }}
.shelf-head {{ display:flex; justify-content:space-between; align-items:baseline; margin-bottom:8px; font-size:15px; }}
.shelf-svg {{ margin-top:0 !important; }}
.leg-wrap {{ display:flex; flex-wrap:wrap; gap:8px 18px; margin-top:10px; font-size:12.5px; color:var(--ink2); }}
.leg-item {{ display:inline-flex; align-items:center; gap:5px; white-space:nowrap; }}
.leg-dot {{ display:inline-block; width:9px; height:9px; border-radius:2px; flex-shrink:0; }}
.table-wrap {{ overflow-x:auto; margin:16px 0 12px; }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }}
th {{ text-align:left; font-size:12.5px; font-weight:700; color:var(--mute); padding:10px 14px 10px 0; border-bottom:1.5px solid var(--ink); white-space:nowrap; }}
td {{ padding:12px 14px 12px 0; border-bottom:1px solid var(--hair); vertical-align:top; }}
td.track-cell {{ min-width:120px; white-space:nowrap; }}
td.num {{ font-variant-numeric:tabular-nums; white-space:nowrap; }}
svg.chart {{ width:100%; height:auto; display:block; margin-top:16px; }}
.trio {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:30px; margin-top:18px; padding-top:18px; border-top:1px solid var(--hair); }}
.trio-sub {{ font-size:13.5px; font-weight:700; margin-bottom:10px; color:var(--accent-text); }}
.hero-list {{ list-style:none; margin:0; padding:0; }}
.hero-list li {{ padding:9px 0; border-bottom:1px solid var(--hair); font-size:13.5px; }}
.hero-list li:last-child {{ border-bottom:none; }}
.sku-top {{ display:flex; justify-content:space-between; align-items:baseline; gap:8px; margin-bottom:2px; }}
.sku-price {{ font-size:13px; font-weight:700; white-space:nowrap; }}
.type-pill {{ display:inline-block; margin-left:6px; padding:1px 6px; font-size:11px; font-weight:600; color:#78350F; background:#FEF3C7; border-radius:3px; vertical-align:middle; }}
.balanced-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:20px 28px; margin-top:16px; }}
.balanced-grid.two-col {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
.role-card {{ padding:16px 18px; background:var(--band); border-top:2px solid var(--accent); }}
.role-sum {{ font-size:13.5px; color:var(--ink); margin:0 0 8px; font-weight:600; }}
.clean-list {{ margin:0; padding-left:18px; font-size:13.5px; color:var(--ink2); }}
.clean-list li {{ margin-bottom:5px; }}
.archive-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:30px; margin-top:16px; }}
.archive-col h3 {{ font-size:15px; font-weight:800; padding-bottom:8px; margin:0 0 12px; border-bottom:1.5px solid var(--ink); }}
.arch-grp {{ margin-bottom:12px; }}
.arch-head {{ display:flex; justify-content:space-between; font-size:13px; font-weight:700; margin-bottom:3px; gap:8px; }}
.arch-meta {{ font-size:12px; font-weight:500; color:var(--mute); white-space:nowrap; }}
.arch-items {{ font-size:12.5px; line-height:1.65; color:var(--mute); margin:0; }}
.sku-p {{ white-space:nowrap; }}
.upsell-box {{ margin-top:14px; padding-top:10px; border-top:1px dashed var(--hair); }}
.footer {{ margin-top:56px; padding-top:14px; border-top:1px solid var(--hair); font-size:12px; color:var(--mute); }}
@media screen and (max-width:900px) {{ .hero {{ grid-template-columns:1fr; }} .hero-anchor {{ border-left:none; border-top:1px solid var(--hair); padding-left:0; padding-top:18px; }} .balanced-grid.two-col {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body>
<main>
  <header class="hero">
    <div>
      <h1>{_esc(headline)}</h1>
      <p class="deck">按在售现制饮品的小程序日常价统一比价口径，拆解全量去重 SKU 的货架结构、心理价格带、三轨定价与主卖单品。</p>
    </div>
    <div class="hero-anchor">
      <div class="anchor-num">{anchor_val}</div>
      <p class="anchor-cap">{_esc(anchor_cap)}</p>
      <div class="anchor-meta">{_esc(result.get('perspective', {}).get('mode_label', '客观中立 · 商品企划横评'))} · {total_all_skus} SKU ({sku_split})</div>
    </div>
  </header>
  {warn_banner}
  <div class="fact-strip">{fact_cols}</div>

  <section class="sec">
    <h2>排面结构：各品牌把货架资源押在了哪里？</h2>
    {''.join(shelf_blocks)}
  </section>

  <section class="sec">
    <h2>心理价格带分布：在售饮品打在哪个区间？</h2>
    <p class="dim">仅统计在售现制饮品（已剔除售罄项及甜品/烘焙/瓶装零售），横轴为行业标准 5 档心理价格带。</p>
    {price_band_svg}
  </section>

  <section class="sec">
    <h2>核心硬指标全景对照</h2>
    <div class="table-wrap"><table>
      <thead><tr><th>品牌与样本口径</th><th>SKU 构成</th><th>小程序均价</th><th>门市均价与让利</th><th>饮品价格带</th><th>客单抬升体系</th></tr></thead>
      <tbody>{overview_rows}</tbody>
    </table></div>
  </section>

  <section class="sec">
    <h2>消费者进店买单的“主卖王牌”</h2>
    <p class="dim">提取菜单带“推荐/新品/招牌/爆款/人气”等显性标签的 SKU；非饮品类主推单品已附品类角标，避免与饮品价格带混淆。</p>
    <div class="trio">{hero_cols}</div>
  </section>
  {_render_report_blocks(result)}
  <section class="sec">
    <h2>附录：全量去重 SKU 与小料升级索引</h2>
    <div class="archive-grid">{appendix_cols}</div>
  </section>

  <div class="footer">Generated by bev-menu-analysis v3.2 · By Eadan Lab · DM Sans + Source Han Sans SC (Offline Zero-Dependency)</div>
</main>
</body>
</html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Beverage Menu & Merchandising Benchmark Engine v3.2.")
    parser.add_argument("input_json", help="Path to single-brand or multi-brand menu JSON.")
    parser.add_argument("--focal", dest="focal_brand", default=None, help="Optional focal brand name (own brand perspective).")
    parser.add_argument("--roles", dest="role_lens", default=None, help="Optional comma-separated role lenses (e.g. '研发,营销').")
    parser.add_argument("--html", dest="html_out", default=None, help="Optional path to save static HTML report.")
    parser.add_argument("--check", action="store_true", help="Validate schema & data quality warnings without HTML output.")
    args = parser.parse_args()

    try:
        with open(args.input_json, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if args.focal_brand:
            payload["focal_brand"] = args.focal_brand
        if args.role_lens:
            payload["role_lens"] = args.role_lens
        result = analyze_menu(payload)
        if args.html_out and not args.check:
            with open(args.html_out, "w", encoding="utf-8") as hf:
                hf.write(render_html_dashboard(result))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, MenuAnalysisError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
