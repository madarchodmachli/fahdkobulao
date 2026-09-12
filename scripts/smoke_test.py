#!/usr/bin/env python3
from __future__ import annotations

import os
import sys

import httpx


def main() -> int:
    base_url = os.getenv("SMOKE_API_BASE_URL", "http://localhost:8000")
    try:
        with httpx.Client(base_url=base_url, timeout=20.0) as client:
            password = os.getenv("SMOKE_OWNER_PASSWORD")
            if password:
                client.post("/auth/login", json={"password": password}).raise_for_status()
            health = client.get("/health").raise_for_status().json()
            assert health["status"] == "ok"
            assert health["chunk_count"] == 108
            sections = client.get("/sections").raise_for_status().json()
            assert len(sections) == 31
            profiles = client.get("/profiles").raise_for_status().json()
            assert any(item["id"] == "NEUTRAL_ROMAN_URDU" for item in profiles)
            models = client.get("/models").raise_for_status().json()
            available = [item for item in models if item["available"] and item["role"] == "generator"]
            print(f"Generation model available: {bool(available)}")
            if os.getenv("RUN_LLM_SMOKE_TEST", "false").lower() == "true":
                if not available:
                    raise AssertionError("RUN_LLM_SMOKE_TEST is true but no generation model is available")
                payload = {
                    "target_mode": "section",
                    "section_id": sections[0]["section_id"],
                    "scenario": None,
                    "profile_id": "NEUTRAL_ROMAN_URDU",
                    "model_config_id": available[0]["id"],
                    "operator_instruction": "Keep this smoke test concise.",
                }
                result = client.post("/generate", json=payload, timeout=290.0).raise_for_status().json()
                assert result["status"] == "completed"
                assert result["exportable"] is True
    except Exception:
        print("Smoke test failed. Check owner login, database setup, corpus, and model configuration. No credentials were logged.", file=sys.stderr)
        return 1
    print("Smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
