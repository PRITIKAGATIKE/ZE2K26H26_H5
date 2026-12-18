import os
import uuid
from datetime import datetime, timezone
from typing import Optional

import requests


DEFAULT_API_URL = os.environ.get("H5_API_BASE_URL", "http://127.0.0.1:8000")


class ApiClientError(RuntimeError):
    pass


class AshaDashboardClient:
    """Thin HTTP client connecting the Streamlit ASHA Master Dashboard to the FastAPI backend."""

    def __init__(self, base_url: str = DEFAULT_API_URL, token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.session = requests.Session()

    def _headers(self) -> dict:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, **kwargs):
        url = f"{self.base_url}{path}"
        timeout = kwargs.pop("timeout", 15)
        try:
            resp = self.session.request(method, url, headers=self._headers(), timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            raise ApiClientError(f"Cannot reach backend at {self.base_url}: {exc}") from exc

        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except Exception:
                detail = resp.text
            raise ApiClientError(f"HTTP {resp.status_code}: {detail}")
        return resp.json()

    def health(self) -> dict:
        return self._request("GET", "/api/health", timeout=5)

    def list_ashas(self) -> list[dict]:
        return self._request("GET", "/api/ashas", timeout=5)

    def login_asha(self, asha_id: str, passcode: str) -> dict:
        return self._request(
            "POST",
            "/api/auth/login",
            json={
                "user_id": asha_id,
                "role": "asha",
                "passcode": passcode,
                "device_id": f"streamlit-{asha_id}",
                "platform": "streamlit_web",
                "app_version": "1.0.0",
            },
        )

    def logout(self) -> dict:
        return self._request("POST", "/api/auth/logout")

    def get_patients(self, asha_id: str, village: Optional[str] = None) -> list[dict]:
        params = {"village": village} if village else {}
        return self._request("GET", f"/api/asha/{asha_id}/patients", params=params)

    def get_inbox(
        self,
        asha_id: str,
        village: Optional[str] = None,
        priority: Optional[str] = None,
        unread_only: bool = False,
        search: Optional[str] = None,
    ) -> list[dict]:
        params = {"unread_only": str(unread_only).lower()}
        if village and village != "All":
            params["village"] = village
        if priority and priority != "All":
            params["priority"] = priority
        if search and search.strip():
            params["search"] = search.strip()
        return self._request("GET", f"/api/asha/{asha_id}/inbox", params=params)

    def get_messages(self, conversation_id: str, limit: int = 200) -> list[dict]:
        return self._request("GET", f"/api/conversations/{conversation_id}/messages", params={"limit": limit})

    def send_reply(self, conversation_id: str, content: str, priority: str = "normal") -> dict:
        return self._request(
            "POST",
            "/api/messages",
            json={
                "message_id": str(uuid.uuid4()),
                "conversation_id": conversation_id,
                "content": content,
                "client_timestamp": datetime.now(timezone.utc).isoformat(),
                "priority": priority,
                "request_ai_response": False,
                "request_human_asha": False,
            },
        )

    def acknowledge_message(self, message_id: str, status: str = "read_by_recipient") -> dict:
        return self._request(
            "POST",
            f"/api/messages/{message_id}/acknowledge",
            json={"status": status},
        )

    def update_priority(self, conversation_id: str, priority: str) -> dict:
        return self._request(
            "POST",
            f"/api/conversations/{conversation_id}/priority",
            json={"priority": priority},
        )

    def sync(self, asha_id: str, last_sync_timestamp: Optional[str] = None) -> dict:
        payload = {"device_id": f"streamlit-{asha_id}", "outgoing_messages": [], "acknowledgements": []}
        if last_sync_timestamp:
            payload["last_sync_timestamp"] = last_sync_timestamp
        return self._request("POST", "/api/sync", json=payload)

    def get_audit_logs(self, limit: int = 50) -> list[dict]:
        return self._request("GET", "/api/audit-logs", params={"limit": limit})
