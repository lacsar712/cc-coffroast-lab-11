# -*- coding: utf-8 -*-
"""焙十一号 · 甲乙丙红测：草稿生豆禁止开色泽杯测。

甲：草稿生豆仍写出开杯测次、杯测列上涨（写口门闩）。
乙：开杯齐套灯误把草稿生豆涂成可测绿（roast_gate 灯号）。
丙：同一草稿生豆关联批两端抢登色泽双落（并发同锁）。
"""
import json
import threading
from pathlib import Path


def _boot(tmp_path, monkeypatch):
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", str(Path(__file__).resolve().parents[1] / "frontend"))
    from seed import seed_data
    seed_data()


def _token():
    from auth import login
    return login("dispatcher", "coffroast")


def _cup_count(batch_no):
    from db import connect
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM cup_color WHERE batch_no=?", (batch_no,)
        ).fetchone()["c"]


def test_roast11_jia_draft_bean_cup_write_rejected(tmp_path, monkeypatch):
    """甲红：草稿生豆偷开杯，写口必须拒、正式零增、生豆仍草稿；定档后才放行。"""
    _boot(tmp_path, monkeypatch)
    from services import beans_svc, batches_svc, cups_svc
    from http_core import handle

    bean = beans_svc.create_item(
        {"bean_lot": "BEAN-HAWAII-D", "origin": "HAWAII", "kg": 10.0, "status": "草稿"},
        "tester",
    )
    batches_svc.create_item(
        {"batch_no": "BATC-HAWAII-D", "bean_lot": "BEAN-HAWAII-D", "charge_kg": 8.0, "status": "试焙"},
        "tester",
    )

    before = len(cups_svc.list_items())
    payload = {"cup_no": "CUP-D-1", "batch_no": "BATC-HAWAII-D", "agtron": 65.0, "status": "待测"}

    # 服务层：拒因必须点名草稿
    try:
        cups_svc.create_item(dict(payload), "tester")
    except ValueError as e:
        assert "草稿" in str(e)
    else:
        raise AssertionError("草稿生豆开杯测未被拦阻")

    # 正式零增：杯测册一条都不许落
    assert len(cups_svc.list_items()) == before
    assert _cup_count("BATC-HAWAII-D") == 0

    # HTTP 层：400 + 拒因，同样零增
    st, body, _ct, _sc, _dc, _redir = handle(
        "POST", "/api/cups", dict(payload), {}, {"X-Coffroast-Token": _token()}
    )
    assert st == 400
    assert "草稿" in json.loads(body.decode("utf-8"))["error"]
    assert len(cups_svc.list_items()) == before
    assert _cup_count("BATC-HAWAII-D") == 0

    # 生豆详情仍对草稿态，不许借杯测自动定档
    assert beans_svc.get_item(bean["id"])["status"] == "草稿"

    # 定档后开杯才挂已入档轨：正式生豆可开杯且仅增一条
    beans_svc.update_status(bean["id"], "正式", "tester")
    opened = cups_svc.create_item(dict(payload), "tester")
    assert opened["cup_no"] == "CUP-D-1"
    assert len(cups_svc.list_items()) == before + 1
    assert _cup_count("BATC-HAWAII-D") == 1


def test_roast11_yi_gate_light_red_for_draft_bean(tmp_path, monkeypatch):
    """乙红：齐套灯不得把草稿生豆关联批涂成可测绿；定档后转绿。"""
    _boot(tmp_path, monkeypatch)
    from services import beans_svc, batches_svc, roast_gate

    beans_svc.create_item(
        {"bean_lot": "BEAN-HAWAII-E", "origin": "HAWAII", "kg": 10.0, "status": "草稿"},
        "tester",
    )
    batch = batches_svc.create_item(
        {"batch_no": "BATC-HAWAII-E", "bean_lot": "BEAN-HAWAII-E", "charge_kg": 8.0, "status": "试焙"},
        "tester",
    )

    snap = roast_gate.snapshot("BATC-HAWAII-E")
    gate = snap["cup_gate"]
    assert gate["ok"] is False
    assert {row["bean_lot"] for row in gate["blocked"]} >= {"BEAN-HAWAII-E"}
    assert {row["batch_no"] for row in gate["blocked"]} >= {"BATC-HAWAII-E"}

    cup_checks = [c for c in snap["readiness"]["checks"] if c["title"] == "cups_bean_gate"]
    assert cup_checks and cup_checks[0]["ok"] is False
    assert "草稿" in cup_checks[0]["detail"]

    triage = roast_gate.triage()
    assert any(
        i["ref"] == "BATC-HAWAII-E" and "草稿" in i["text"] for i in triage["items"]
    )

    # 定档后：灯转绿，阻断队列撤下该批
    bean_id = next(
        row["id"] for row in beans_svc.list_items() if row["bean_lot"] == "BEAN-HAWAII-E"
    )
    beans_svc.update_status(bean_id, "正式", "tester")
    snap2 = roast_gate.snapshot("BATC-HAWAII-E")
    assert snap2["cup_gate"]["ok"] is True
    assert all(row["batch_no"] != batch["batch_no"] for row in snap2["cup_gate"]["blocked"])
    assert not any(
        i["ref"] == "BATC-HAWAII-E" for i in roast_gate.triage()["items"]
    )


def test_roast11_bing_concurrent_draft_cup_no_double_write(tmp_path, monkeypatch):
    """丙红：同一草稿生豆关联批两路抢登色泽，必须双双被拒、零双落。"""
    _boot(tmp_path, monkeypatch)
    from services import beans_svc, batches_svc, cups_svc

    beans_svc.create_item(
        {"bean_lot": "BEAN-HAWAII-F", "origin": "HAWAII", "kg": 10.0, "status": "草稿"},
        "tester",
    )
    batches_svc.create_item(
        {"batch_no": "BATC-HAWAII-F", "bean_lot": "BEAN-HAWAII-F", "charge_kg": 8.0, "status": "试焙"},
        "tester",
    )

    barrier = threading.Barrier(2)
    errors: list[Exception] = []

    def worker(cup_no: str) -> None:
        try:
            barrier.wait()
            cups_svc.create_item(
                {"cup_no": cup_no, "batch_no": "BATC-HAWAII-F", "agtron": 66.0, "status": "待测"},
                "tester-" + cup_no,
            )
        except Exception as exc:  # noqa: BLE001 - 并发两路都必须带拒因回来
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=("CUP-RACE-1",))
    t2 = threading.Thread(target=worker, args=("CUP-RACE-2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(errors) == 2
    assert all("草稿" in str(e) for e in errors)
    assert _cup_count("BATC-HAWAII-F") == 0

    # 定档后同窗同 cup_no 也不得双写：唯一索引 + 写锁兜底
    bean_id = next(
        row["id"] for row in beans_svc.list_items() if row["bean_lot"] == "BEAN-HAWAII-F"
    )
    beans_svc.update_status(bean_id, "正式", "tester")
    cups_svc.create_item(
        {"cup_no": "CUP-DUP", "batch_no": "BATC-HAWAII-F", "agtron": 66.0, "status": "待测"},
        "tester",
    )
    try:
        cups_svc.create_item(
            {"cup_no": "CUP-DUP", "batch_no": "BATC-HAWAII-F", "agtron": 67.0, "status": "待测"},
            "tester",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("同窗同 cup_no 双写未被拦住")
    assert _cup_count("BATC-HAWAII-F") == 1
