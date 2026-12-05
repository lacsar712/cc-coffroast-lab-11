# -*- coding: utf-8 -*-
"""联读门闩 · 咖啡烘焙曲线台。"""
from __future__ import annotations
from typing import Any
from db import connect


def cup_bean_gate(ref: str = "") -> dict[str, Any]:
    """色泽杯测门灯：草稿生豆关联批一律亮红，齐套灯不得涂绿。"""
    from services import cups_svc
    blocked = cups_svc.draft_blocked_batches()
    eligible = cups_svc.eligible_batches()
    if ref:
        blocked = [r for r in blocked if r.get("batch_no") == ref or r.get("bean_lot") == ref]
    return {
        "ok": not blocked,
        "blocked": blocked,
        "eligible": eligible,
        "summary_zh": "草稿生豆关联批禁开色泽杯测" if blocked else "可测批均挂已入档生豆轨",
    }


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
            "beans": conn.execute("SELECT * FROM green_bean ORDER BY id DESC LIMIT 8").fetchall(),
            "batches": conn.execute("SELECT * FROM roast_batch ORDER BY id DESC LIMIT 8").fetchall(),
            "curves": conn.execute("SELECT * FROM roast_curve ORDER BY id DESC LIMIT 8").fetchall(),
            "cracks": conn.execute("SELECT * FROM first_crack ORDER BY id DESC LIMIT 8").fetchall(),
            "cools": conn.execute("SELECT * FROM bean_cool ORDER BY id DESC LIMIT 8").fetchall(),
            "cups": conn.execute("SELECT * FROM cup_color ORDER BY id DESC LIMIT 8").fetchall(),
            "moistures": conn.execute("SELECT * FROM moisture_recheck ORDER BY id DESC LIMIT 8").fetchall(),
            "packs": conn.execute("SELECT * FROM pack_seal ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    # 杯测门闩：草稿生豆关联批必须显式亮红，防齐套灯假绿
    gate = cup_bean_gate(ref)
    checks.append({
        "title": "cups_bean_gate",
        "ok": gate["ok"],
        "detail": (
            f"引用={ref} · {gate['summary_zh']}"
            + (" · 拦阻批=" + ",".join(r["batch_no"] for r in gate["blocked"])
               if gate["blocked"] else "")
        ),
    })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "cup_gate": gate,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（含色泽杯测草稿生豆门闩）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    # 草稿生豆关联批逐条入阻断队列，拒因停在杯测条上
    for row in snap["cup_gate"]["blocked"]:
        items.append({
            "kind": "草稿拦阻",
            "ref": row.get("batch_no"),
            "text": (
                f"生豆 {row.get('bean_lot')} 仍为草稿档"
                f"（{row.get('bean_status')}），色泽杯测写口已拦"
            ),
        })
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '咖啡烘焙曲线台', "triage": t, "chain": '生豆入仓 → 烘焙批 → 温升曲线 → 一爆标记 → 出豆冷却 → 色泽杯测 → 含水复测 → 出厂封袋', "rules": rules_bundle()}
