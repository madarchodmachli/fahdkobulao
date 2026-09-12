from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, base_url: str | None = None) -> None:
        self._client = httpx.Client(base_url=base_url or os.getenv("API_BASE_URL", "http://localhost:8000"), timeout=195.0)

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            detail = ""
            if getattr(exc, "response", None) is not None:
                try:
                    detail = f": {exc.response.json()}"
                except Exception:
                    detail = f": {exc.response.text}"
            raise ApiError(f"API request failed{detail}") from exc
        return response.json()

    def get(self, path: str, **params: Any) -> Any:
        return self.request("GET", path, params={key: value for key, value in params.items() if value is not None})

    def post(self, path: str, payload: dict | None = None) -> Any:
        return self.request("POST", path, json=payload)

    def put(self, path: str, payload: dict) -> Any:
        return self.request("PUT", path, json=payload)


@st.cache_resource
def api() -> ApiClient:
    return ApiClient()

