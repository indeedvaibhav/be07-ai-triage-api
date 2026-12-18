"""Run the eight hand-labelled eval cases against a live API URL."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
BASE_URL = os.getenv("EVAL_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def main() -> int:
    matched = 0
    failures = []
    with httpx.Client(timeout=65.0) as client:
        for case in CASES:
            response = client.post(f"{BASE_URL}/ai/triage", json={
                "subject": case["subject"], "message": case["message"]
            })
            try:
                body = response.json()
            except ValueError:
                body = {"error": "non-JSON response"}
            actual = body.get("category") if response.is_success and isinstance(body, dict) else None
            passed = actual == case["expected_category"]
            matched += int(passed)
            print(json.dumps({"id": case["id"], "expected": case["expected_category"],
                              "actual": actual, "http_status": response.status_code,
                              "pass": passed}, ensure_ascii=False))
            if not passed:
                failures.append(case["id"])
    print(json.dumps({"run_date_utc": datetime.now(timezone.utc).date().isoformat(),
                      "prompt_version": "triage-v1", "matched": matched,
                      "total": len(CASES), "score": f"{matched}/{len(CASES)}",
                      "failed_cases": failures}, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
