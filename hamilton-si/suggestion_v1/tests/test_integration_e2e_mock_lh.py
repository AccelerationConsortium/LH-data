"""
End-to-end campaign flow: FastAPI + real Postgres + deterministic "mock LH" raw submissions.

Run from repo root with:
  RUN_E2E_SUGGESTION_V1=1 PYTHONPATH=. pytest suggestion_v1/tests/test_integration_e2e_mock_lh.py -v --tb=short

Requires a reachable Postgres (see suggestion_v1/.env) and schema from schema.sql.
Idempotent seed: suggestion_v1.seed_demo (demo device + liquids + analysis profiles).

The 96-scale multi-target test runs many Ax rounds and typically takes several minutes.
"""

from __future__ import annotations

import os
import time
import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import text

from suggestion_v1.api import create_app
from suggestion_v1.db import create_pg_engine
from suggestion_v1.repository import SuggestionRepository
from suggestion_v1.service import SuggestionService

# Multi-target "production scale" E2E: four volumes, 96 closed suggestions before early convergence.
# Target 0: screening(16) + bayesian 5×4; targets 1–3: bayesian 5×4 each → 16+20+20+20+20 = 96.
_E2E_96_TARGET_VOLUMES_UL = [180.0, 140.0, 100.0, 60.0]
_E2E_96_SCREENING_ROUND = 16
_E2E_96_BAYESIAN_ROUND = 4
_E2E_96_BAYESIAN_MAX_ROUNDS = 5
_E2E_96_EXPECTED_CLOSED = (
    _E2E_96_SCREENING_ROUND + len(_E2E_96_TARGET_VOLUMES_UL) * _E2E_96_BAYESIAN_ROUND * _E2E_96_BAYESIAN_MAX_ROUNDS
)


def _ensure_demo_seed() -> None:
    from suggestion_v1.seed_demo import main as seed_demo_main

    seed_demo_main()


def _demo_device_liquid_ids() -> tuple[int, int]:
    engine = create_pg_engine()
    with engine.connect() as conn:
        did = conn.execute(
            text("SELECT device_id FROM devices WHERE serial_number = :sn LIMIT 1"),
            {"sn": "demo-device-001"},
        ).scalar()
        lid = conn.execute(text("SELECT liquid_id FROM liquids WHERE name = :n LIMIT 1"), {"n": "water"}).scalar()
    if did is None or lid is None:
        raise RuntimeError("Seed demo device/liquid not found after seed_demo")
    return int(did), int(lid)


class MockLiquidHandler:
    """Simulates an LH submitting raw absorbance (→ volume_ul) and elapsed_s per replicate."""

    def __init__(self, client: TestClient):
        self._client = client

    def submit_completed_observation(
        self,
        *,
        suggestion_id: int,
        target_volume_ul: float,
        replicate_index: int = 1,
        volume_noise_ul: float = 0.0,
        elapsed_s: float = 22.0,
    ) -> None:
        slope = 1000.0
        absorbance = (float(target_volume_ul) + float(volume_noise_ul)) * slope
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        for metric, value in (("absorbance", absorbance), ("elapsed_s", elapsed_s)):
            resp = self._client.post(
                "/v1/raw-results",
                json={
                    "suggestion_id": suggestion_id,
                    "metric": metric,
                    "value": value,
                    "unit": "au" if metric == "absorbance" else "s",
                    "replicate_index": replicate_index,
                    "payload_json": {"mock_lh": True},
                    "observed_at": observed_at,
                },
            )
            assert resp.status_code in (200, 201, 202), (resp.status_code, resp.text)


def _stop_active_campaign_for_device(client: TestClient, device_id: int) -> None:
    r = client.get(
        f"/v1/devices/{device_id}",
        params={"include_active_campaign_summary": "true"},
    )
    assert r.status_code == 200, r.text
    ac = r.json().get("active_campaign")
    if not ac or not ac.get("campaign_id"):
        return
    cid = int(ac["campaign_id"])
    sr = client.post(f"/v1/campaigns/{cid}/stop", json={"reason": "e2e cleanup before new campaign"})
    assert sr.status_code == 200, sr.text


@unittest.skipUnless(
    os.getenv("RUN_E2E_SUGGESTION_V1", "").strip().lower() in ("1", "true", "yes"),
    "Set RUN_E2E_SUGGESTION_V1=1 to run (uses live Postgres from .env)",
)
class IntegrationE2eMockLhTests(unittest.TestCase):
    def setUp(self) -> None:
        _ensure_demo_seed()
        self.device_id, self.liquid_id = _demo_device_liquid_ids()
        engine = create_pg_engine()
        self.repository = SuggestionRepository(engine=engine)
        self.service = SuggestionService(repository=self.repository)
        self.client = TestClient(create_app(self.service))
        self.mock_lh = MockLiquidHandler(self.client)

    def test_full_campaign_screening_then_bayesian_api_and_db(self) -> None:
        _stop_active_campaign_for_device(self.client, self.device_id)
        stamp = int(time.time())
        name = f"e2e-mock-lh-{stamp}"
        create_resp = self.client.post(
            "/v1/campaigns",
            json={
                "name": name,
                "device_id": self.device_id,
                "liquid_id": self.liquid_id,
                "strategy_name": "screening_then_bayesian",
                "objective_config": {"target_volume_ul": 100.0},
                "override_config": {
                    "screening.round_size": 2,
                    "screening.replicates": 1,
                    "bayesian.round_size": 1,
                    "bayesian.max_rounds": 2,
                    "bayesian.replicates": 1,
                    "ax.sobol_trials": 2,
                },
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        campaign_id = create_resp.json()["campaign_id"]

        start_resp = self.client.post(f"/v1/campaigns/{campaign_id}/start")
        self.assertEqual(start_resp.status_code, 200, start_resp.text)

        max_outer = 80
        closed_suggestions = 0
        for _ in range(max_outer):
            r = self.client.post(f"/v1/devices/{self.device_id}/request-suggestions")
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            suggestions = body.get("suggestions") or []
            if not suggestions:
                camp = self.client.get(f"/v1/campaigns/{campaign_id}").json()
                if camp.get("status") in ("completed", "stopped", "failed"):
                    break
                time.sleep(0.05)
                continue
            # Response model omits DB `status`; service only returns rows already filtered to available.
            for s in suggestions:
                sid = int(s["suggestion_id"])
                tv = float(s.get("target_volume_ul") or 100.0)
                self.mock_lh.submit_completed_observation(
                    suggestion_id=sid,
                    target_volume_ul=tv,
                    replicate_index=1,
                    volume_noise_ul=0.15 * (sid % 3),
                    elapsed_s=18.0 + (sid % 5),
                )
                closed_suggestions += 1
        final = self.client.get(f"/v1/campaigns/{campaign_id}").json()
        self.assertIn(
            final.get("status"),
            ("completed", "active", "stopped"),
            msg=f"unexpected terminal status={final.get('status')} closed_suggestions={closed_suggestions}",
        )
        self.assertGreaterEqual(closed_suggestions, 1, "expected at least one closed suggestion from mock LH")
        if final.get("status") == "completed":
            self.assertIsNotNone(final.get("completed_at"))

    def test_multi_target_ninety_six_suggestion_scale(self) -> None:
        """Four targets, ~96 sequential arms, Ax Bayesian on every target (screening only on first)."""
        _stop_active_campaign_for_device(self.client, self.device_id)
        stamp = int(time.time())
        name = f"e2e-mock-lh-96scale-{stamp}"
        create_resp = self.client.post(
            "/v1/campaigns",
            json={
                "name": name,
                "device_id": self.device_id,
                "liquid_id": self.liquid_id,
                "strategy_name": "screening_then_bayesian",
                "objective_config": {"target_volumes_ul": list(_E2E_96_TARGET_VOLUMES_UL)},
                "override_config": {
                    "screening.round_size": _E2E_96_SCREENING_ROUND,
                    "screening.replicates": 1,
                    "bayesian.round_size": _E2E_96_BAYESIAN_ROUND,
                    "bayesian.max_rounds": _E2E_96_BAYESIAN_MAX_ROUNDS,
                    "bayesian.replicates": 1,
                    # Never finish early on volume error so we exercise the full suggestion budget.
                    "bayesian.convergence_threshold": -1.0,
                    "ax.sobol_trials": 12,
                },
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        campaign_id = int(create_resp.json()["campaign_id"])

        start_resp = self.client.post(f"/v1/campaigns/{campaign_id}/start")
        self.assertEqual(start_resp.status_code, 200, start_resp.text)

        max_outer = 2500
        closed_suggestions = 0
        for _ in range(max_outer):
            r = self.client.post(f"/v1/devices/{self.device_id}/request-suggestions")
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            suggestions = body.get("suggestions") or []
            if not suggestions:
                camp = self.client.get(f"/v1/campaigns/{campaign_id}").json()
                if camp.get("status") in ("completed", "stopped", "failed"):
                    break
                time.sleep(0.05)
                continue
            for s in suggestions:
                sid = int(s["suggestion_id"])
                tv = float(s.get("target_volume_ul") or _E2E_96_TARGET_VOLUMES_UL[0])
                self.mock_lh.submit_completed_observation(
                    suggestion_id=sid,
                    target_volume_ul=tv,
                    replicate_index=1,
                    volume_noise_ul=0.12 * (sid % 5),
                    elapsed_s=16.0 + (sid % 7),
                )
                closed_suggestions += 1

        final = self.client.get(f"/v1/campaigns/{campaign_id}").json()
        self.assertEqual(
            final.get("status"),
            "completed",
            msg=f"expected full run to complete status={final.get('status')} closed={closed_suggestions}",
        )
        self.assertEqual(
            closed_suggestions,
            _E2E_96_EXPECTED_CLOSED,
            msg="closed suggestion count should match planned screening + bayesian schedule",
        )
        self.assertIsNotNone(final.get("completed_at"))


if __name__ == "__main__":
    unittest.main()
