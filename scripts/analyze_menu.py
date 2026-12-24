#!/usr/bin/env python3
"""Deterministic beverage menu & merchandising benchmark engine (v3.1, zero external deps)."""

import argparse
import html
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional


class MenuAnalysisError(ValueError):
    """Raised when input menu JSON violates schema or business rules."""


VALID_ITEM_TYPES = {"drink", "dessert", "snack", "bottled"}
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
        out = []
        for label, pred in buckets:
            cnt = sum(1 for p in prices if pred(p))
            out.append({"band": label, "sku_count": cnt, "share_pct": round(cnt / total * 100.0, 1)})
        return out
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
) -> Dict[str, Any]:
    brand_name = str(brand_payload.get("brand_name") or "未命名品牌")
    sample_scope = str(brand_payload.get("sample_scope") or "常规门店菜单")
    channel_type = str(brand_payload.get("channel_type") or "常规门店")
    items_raw = brand_payload.get("items")
    if not isinstance(items_raw, list) or len(items_raw) == 0:
        raise MenuAnalysisError(f"Brand '{brand_name}' must contain a non-empty 'items' list.")

    type_counts: Counter = Counter()
    series_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    active_drinks: List[Dict[str, Any]] = []
    sold_out_items: List[Dict[str, Any]] = []
    hero_skus: List[Dict[str, Any]] = []

    for raw in items_raw:
        if not isinstance(raw, dict) or not raw.get("name"):
            raise MenuAnalysisError(f"Invalid item entry in brand '{brand_name}'.")
        itype = str(raw.get("item_type", "drink")).strip().lower()
        if itype not in VALID_ITEM_TYPES:
            raise MenuAnalysisError(f"Invalid item_type '{itype}' for '{raw.get('name')}'. Allowed: {sorted(VALID_ITEM_TYPES)}")
        sold_out = bool(raw.get("sold_out", False))
        cat = str(raw.get("category") or "未分类")
        tags = [str(t) for t in (raw.get("tags") or [])]
        price = float(raw["price"]) if raw.get("price") is not None else None
        store_price = float(raw["store_price"]) if raw.get("store_price") is not None else price
        coupon_price = float(raw["coupon_price"]) if raw.get("coupon_price") is not None else price

        item_norm = {
            "name": str(raw["name"]),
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

    if not active_drinks:
        raise MenuAnalysisError(f"Brand '{brand_name}' has no active priced drink SKUs.")

    total_skus = len(items_raw)
    mp_prices = [x["price"] for x in active_drinks]
    store_prices = [x["store_price"] for x in active_drinks if x["store_price"] is not None]
    coupon_prices = [x["coupon_price"] for x in active_drinks if x["coupon_price"] is not None]
    discounts = [round(x["store_price"] - x["price"], 2) for x in active_drinks if x["store_price"] is not None]
    has_dual_pricing = any(d > 0 for d in discounts)
    has_coupon_pricing = any(x["coupon_price"] is not None and x["coupon_price"] < x["price"] for x in active_drinks)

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

    return {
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
            "avg_price": round(statistics.mean(mp_prices), 2),
            "median_price": round(statistics.median(mp_prices), 2),
            "store_avg_price": round(statistics.mean(store_prices), 2),
            "coupon_avg_price": round(statistics.mean(coupon_prices), 2),
            "has_dual_pricing": has_dual_pricing,
            "has_coupon_pricing": has_coupon_pricing,
            "avg_mp_discount": round(statistics.mean(discounts), 2),
            "max_mp_discount": round(max(discounts), 2),
        },
        "series_architecture": series_breakdown,
        "hero_skus": hero_skus,
        "price_bands": _compute_price_bands(mp_prices, price_band_mode, band_step),
        "price_gaps": price_gaps,
        "upsell_economics": upsell_economics,
        "brand_intel": brand_intel if isinstance(brand_intel, dict) else {},
    }


def analyze_menu(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise MenuAnalysisError("Input payload must be a JSON object.")

    currency = payload.get("currency", "CNY")
    price_band_mode = payload.get("price_band_mode", "industry")
    band_step = float(payload.get("price_band_step", 4.0))
    gap_threshold = float(payload.get("gap_threshold", 3.0))
    role_lens = _normalize_role_lens(payload.get("role_lens"))
    if price_band_mode not in ("industry", "custom"):
        raise MenuAnalysisError("price_band_mode must be 'industry' or 'custom'.")
    if band_step <= 0:
        raise MenuAnalysisError("price_band_step must be positive.")

    if "brands" not in payload:
        single = analyze_single_brand(payload, currency, price_band_mode, band_step, gap_threshold)
        single["mode"] = "single_brand"
        single["focal_brand"] = payload.get("focal_brand") or single["brand_name"]
        single["perspective"] = _build_perspective(single["focal_brand"], role_lens)
        return single

    brands_raw = payload.get("brands", [])
    if not isinstance(brands_raw, list) or len(brands_raw) == 0:
        raise MenuAnalysisError("'brands' must be a non-empty list.")

    focal_brand = payload.get("focal_brand") or None
    brand_results = [analyze_single_brand(b, currency, price_band_mode, band_step, gap_threshold) for b in brands_raw]
    if len(brand_results) == 1:
        res = brand_results[0]
        res["mode"] = "single_brand"
        res["focal_brand"] = focal_brand or res["brand_name"]
        res["perspective"] = _build_perspective(res["focal_brand"], role_lens)
        return res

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


def _render_perspective_sections(result: Dict[str, Any]) -> str:
    persp = result.get("perspective") or {}
    focal = persp.get("focal_brand")
    roles = persp.get("role_lens") or []
    chunks: List[str] = []

    if result.get("mode") == "multi_brand" and focal:
        deltas = result.get("cross_brand_comparison", {}).get("focal_deltas", [])
        if deltas:
            rows = ""
            for d in deltas:
                p_sign = "+" if d["avg_price_diff"] > 0 else ""
                s_sign = "+" if d["sku_count_diff"] > 0 else ""
                rows += (
                    f"<tr><td><strong>对比 {_esc(d['competitor'])}</strong></td>"
                    f"<td class='num'>{p_sign}¥{d['avg_price_diff']}</td>"
                    f"<td class='num'>{s_sign}{d['sku_count_diff']} SKU</td></tr>"
                )
            chunks.append(
                f"<section class='sec'><h2>己方视角（{_esc(focal)}）：核心差值与攻防坐标</h2>"
                f"<div class='table-wrap'><table><thead><tr><th>对标竞品</th><th>己方均价差（正=我方偏贵）</th><th>己方 SKU 差</th></tr></thead>"
                f"<tbody>{rows}</tbody></table></div></section>"
            )

    if roles:
        role_cols = ""
        for r in roles:
            guide = ROLE_FOCUS_GUIDE.get(r, "结合全量 SKU 架构、价格带与主卖单品，输出该角色专属的落地动作与风险提示。")
            role_cols += f"<div class='trio-col'><div class='trio-sub'>{_esc(r)}视角</div><p class='dim'>{_esc(guide)}</p></div>"
        chunks.append(
            f"<section class='sec'><h2>指定角色透视（{_esc(' / '.join(roles))}）</h2>"
            f"<div class='trio'>{role_cols}</div></section>"
        )

    return "".join(chunks)


def render_html_dashboard(result: Dict[str, Any]) -> str:
    """Render a zero-JS, editorial magazine-style offline static HTML benchmark report (DM Sans + Source Han Sans SC)."""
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

    headline = (
        f"均价只差 ¥{spread:.2f}，{names_joined} 的菜单逻辑有何不同？"
        if is_multi else f"{names_joined} 菜单结构、价格带与主卖单品拆解"
    )
    anchor_val = f"¥{spread:.2f}" if is_multi else f"¥{brands[0]['overview']['avg_price']:.2f}"
    anchor_cap = (
        f"参与对比的 {len(brands)} 个品牌在售饮品小程序日常均价落在 ¥{min(avgs):.2f}–¥{max(avgs):.2f} 区间。"
        if is_multi else f"全店在售现制饮品小程序日常均价（中位数 ¥{brands[0]['overview']['median_price']:.2f}）。"
    )

    fact_cols = ""
    for b in brands:
        ov = b["overview"]
        up = b["upsell_economics"]
        c = brand_colors[b["brand_name"]]
        sub_note = f"券后 ¥{ov['coupon_avg_price']}" if ov["has_coupon_pricing"] else f"小程序让利 -¥{ov['avg_mp_discount']}"
        fact_cols += f"""
        <div class="fact-col">
          <h3>{_esc(b['brand_name'])} · {_esc(b['sample_scope'])}</h3>
          <div class="fact-big">¥{ov['avg_price']} <span style="color:{c}">{sub_note}</span></div>
          <p>{ov['total_skus']} 款去重 SKU（{ov['series_count']} 系列 · 在售饮品 {ov['active_drink_skus']}），价格带 ¥{ov['min_price']}–¥{ov['max_price']}，配置 {up['addon_count']} 种小料与 {up['upgrade_count']} 项升级。</p>
        </div>"""

    seg_colors = ["#1B5E54", "#2D8A7B", "#C26D27", "#365B7D", "#5E8B52", "#C9C2B8"]
    shelf_rows = []
    for idx, b in enumerate(brands):
        y = 26 + idx * 80
        shelf_rows.append(
            f'<text x="0" y="{y+15}" font-size="15" font-weight="700" fill="#1C1917">{_esc(b["brand_name"])}</text>'
            f'<text x="0" y="{y+33}" font-size="12" fill="#6B655E">{b["overview"]["total_skus"]} SKU · {b["overview"]["series_count"]} 系列</text>'
        )
        cx, total_w = 136.0, 688.0
        top_series = b["series_architecture"][:4]
        rest_pct = round(max(0.0, 100.0 - sum(s["share_pct"] for s in top_series)), 1)
        segs = [(s["series"], s["share_pct"], seg_colors[i % 5]) for i, s in enumerate(top_series)]
        if rest_pct > 0.5:
            segs.append(("其余系列", rest_pct, "#C9C2B8"))
        for lbl, pct, col in segs:
            w = total_w * (pct / 100.0)
            tcol = "#1C1917" if col == "#C9C2B8" else "#FFFFFF"
            shelf_rows.append(
                f'<g class="seg"><title>{_esc(b["brand_name"])} · {_esc(lbl)} ({pct}%)</title>'
                f'<rect x="{cx:.1f}" y="{y}" width="{max(w-2, 2):.1f}" height="34" rx="3" fill="{col}"/>'
            )
            if w >= 72:
                short_lbl = f"{lbl[:4]} {pct:.0f}%"
                shelf_rows.append(f'<text x="{cx+w/2:.1f}" y="{y+21}" font-size="12" font-weight="600" fill="{tcol}" text-anchor="middle">{_esc(short_lbl)}</text>')
            shelf_rows.append("</g>")
            cx += w
    shelf_h = max(120, 36 + len(brands) * 80)
    shelf_svg = f'<svg class="chart" viewBox="0 0 840 {shelf_h}"><g font-family="DM Sans,Source Han Sans SC,Noto Sans SC,PingFang SC,Microsoft YaHei,sans-serif">{"".join(shelf_rows)}</g></svg>'

    overview_rows = ""
    for b in brands:
        ov = b["overview"]
        up = b["upsell_economics"]
        c = brand_colors[b["brand_name"]]
        coupon_txt = f"（券后 ¥{ov['coupon_avg_price']}）" if ov["has_coupon_pricing"] else ""
        overview_rows += f"""
        <tr>
          <td><strong>{_esc(b['brand_name'])}</strong><div class="dim">{_esc(b['sample_scope'])}</div></td>
          <td class="num">{ov['total_skus']} 款（{ov['series_count']} 系列）</td>
          <td class="num" style="color:{c};font-weight:700">¥{ov['avg_price']}{coupon_txt}</td>
          <td class="num">¥{ov['store_avg_price']}（让利 -¥{ov['avg_mp_discount']}）</td>
          <td class="num">¥{ov['min_price']}–¥{ov['max_price']}</td>
          <td class="num">{up['addon_count']} 小料 / {up['upgrade_count']} 升级</td>
        </tr>"""

    hero_cols = ""
    for b in brands:
        c = brand_colors[b["brand_name"]]
        lis = "".join(
            f"<li><div class='sku-top'><strong>{_esc(h['name'])}</strong><span class='sku-price' style='color:{c}'>¥{h['price']}</span></div>"
            f"<span class='dim'>{_esc(h['series'])}{' · ' + '/'.join(h['tags'][:2]) if h['tags'] else ''}</span></li>"
            for h in b["hero_skus"][:6]
        ) or "<li class='dim'>菜单未标主推标签（建议补充推荐/招牌标签）</li>"
        hero_cols += f"<div class='trio-col'><div class='trio-sub' style='color:{c}'>{_esc(b['brand_name'])} · 主卖王牌</div><ul class='hero-list'>{lis}</ul></div>"

    appendix_cols = ""
    for b in brands:
        grps = ""
        for s in b["series_architecture"]:
            items_txt = " / ".join(f"{x['name']}({x['price']}元{'·售罄' if x['sold_out'] else ''})" for x in s["skus"])
            p_rng = f"¥{s['min_price']:g}–{s['max_price']:g}" if s["min_price"] is not None else ""
            grps += f"<div class='arch-grp'><div class='arch-head'><span>{_esc(s['series'])}</span><span class='arch-meta'>{s['sku_count']} 款 · {p_rng}</span></div><p class='arch-items'>{_esc(items_txt)}</p></div>"
        appendix_cols += f"<div class='archive-col'><h3>{_esc(b['brand_name'])} · {b['overview']['total_skus']} SKU</h3>{grps}</div>"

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
h1 {{ font-size:clamp(30px,4vw,46px); font-weight:800; line-height:1.16; letter-spacing:-0.022em; margin:0 0 14px; text-wrap:pretty; }}
.deck {{ color:var(--ink2); font-size:16.5px; margin:0; max-width:54ch; }}
.hero-anchor {{ border-left:1px solid var(--hair); padding-left:24px; }}
.anchor-num {{ font-size:clamp(40px,4.8vw,58px); font-weight:800; line-height:1.02; letter-spacing:-0.03em; color:var(--accent); margin:0 0 6px; }}
.anchor-cap {{ font-size:13.5px; color:var(--ink2); margin:0 0 10px; line-height:1.55; }}
.anchor-meta {{ font-size:12px; color:var(--mute); padding-top:8px; border-top:1px solid var(--hair); }}
.fact-strip {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:28px; padding:24px 0 28px; border-bottom:1px solid var(--hair); }}
.fact-col h3 {{ font-size:13.5px; font-weight:700; color:var(--mute); margin:0 0 6px; }}
.fact-big {{ font-size:25px; font-weight:800; letter-spacing:-0.02em; line-height:1.2; margin-bottom:6px; }}
.fact-big span {{ font-size:13.5px; font-weight:600; margin-left:6px; }}
.fact-col p {{ font-size:13.5px; color:var(--ink2); margin:0; line-height:1.6; }}
section.sec {{ margin-top:64px; }}
h2 {{ font-size:clamp(22px,2.4vw,28px); font-weight:800; line-height:1.26; letter-spacing:-0.018em; margin:0 0 14px; text-wrap:pretty; }}
.dim {{ font-size:12.5px; color:var(--mute); }}
.table-wrap {{ overflow-x:auto; margin:16px 0 12px; }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }}
th {{ text-align:left; font-size:12.5px; font-weight:700; color:var(--mute); padding:10px 14px 10px 0; border-bottom:1.5px solid var(--ink); }}
td {{ padding:12px 14px 12px 0; border-bottom:1px solid var(--hair); vertical-align:top; }}
td.num {{ font-variant-numeric:tabular-nums; white-space:nowrap; }}
svg.chart {{ width:100%; height:auto; display:block; margin-top:16px; }}
.trio {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:30px; margin-top:20px; padding-top:20px; border-top:1px solid var(--hair); }}
.trio-sub {{ font-size:13px; font-weight:700; margin-bottom:10px; }}
.hero-list {{ list-style:none; margin:0; padding:0; }}
.hero-list li {{ padding:9px 0; border-bottom:1px solid var(--hair); font-size:13.5px; }}
.hero-list li:last-child {{ border-bottom:none; }}
.sku-top {{ display:flex; justify-content:space-between; align-items:baseline; gap:8px; margin-bottom:2px; }}
.sku-price {{ font-size:13px; font-weight:700; white-space:nowrap; }}
.archive-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:30px; margin-top:16px; }}
.archive-col h3 {{ font-size:15px; font-weight:800; padding-bottom:8px; margin:0 0 12px; border-bottom:1.5px solid var(--ink); }}
.arch-grp {{ margin-bottom:11px; }}
.arch-head {{ display:flex; justify-content:space-between; font-size:13px; font-weight:700; margin-bottom:2px; }}
.arch-meta {{ font-size:12px; font-weight:500; color:var(--mute); }}
.arch-items {{ font-size:12.5px; line-height:1.55; color:var(--mute); margin:0; }}
.footer {{ margin-top:56px; padding-top:14px; border-top:1px solid var(--hair); font-size:12px; color:var(--mute); }}
@media screen and (max-width:900px) {{ .hero {{ grid-template-columns:1fr; }} .hero-anchor {{ border-left:none; border-top:1px solid var(--hair); padding-left:0; padding-top:18px; }} }}
</style>
</head>
<body>
<main>
  <header class="hero">
    <div>
      <h1>{_esc(headline)}</h1>
      <p class="deck">按在售现制饮品的小程序日常价统一比价口径，拆解全量去重 SKU 的货架结构、三轨定价与主卖单品。</p>
    </div>
    <div class="hero-anchor">
      <div class="anchor-num">{anchor_val}</div>
      <p class="anchor-cap">{_esc(anchor_cap)}</p>
      <div class="anchor-meta">{_esc(result.get('perspective', {}).get('mode_label', '客观中立 · 商品企划横评'))} · {total_all_skus} SKU ({sku_split})</div>
    </div>
  </header>

  <div class="fact-strip">{fact_cols}</div>

  <section class="sec">
    <h2>排面结构：各品牌把货架资源押在了哪里？</h2>
    {shelf_svg}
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
    <div class="trio">{hero_cols}</div>
  </section>
  {_render_perspective_sections(result)}
  <section class="sec">
    <h2>附录：全量去重 SKU 完整索引</h2>
    <div class="archive-grid">{appendix_cols}</div>
  </section>

  <div class="footer">Generated by bev-menu-analysis v3.1 · By Eadan Lab · DM Sans + Source Han Sans SC (Offline Zero-Dependency)</div>
</main>
</body>
</html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Beverage Menu & Merchandising Benchmark Engine v3.1.")
    parser.add_argument("input_json", help="Path to single-brand or multi-brand menu JSON.")
    parser.add_argument("--focal", dest="focal_brand", default=None, help="Optional focal brand name (own brand perspective).")
    parser.add_argument("--roles", dest="role_lens", default=None, help="Optional comma-separated role lenses (e.g. '研发,营销').")
    parser.add_argument("--html", dest="html_out", default=None, help="Optional path to save static HTML report.")
    args = parser.parse_args()

    try:
        with open(args.input_json, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if args.focal_brand:
            payload["focal_brand"] = args.focal_brand
        if args.role_lens:
            payload["role_lens"] = args.role_lens
        result = analyze_menu(payload)
        if args.html_out:
            with open(args.html_out, "w", encoding="utf-8") as hf:
                hf.write(render_html_dashboard(result))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, MenuAnalysisError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
