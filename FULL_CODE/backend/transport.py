import base64
import hashlib
import hmac
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone


class MessageTransport(ABC):
    """Transport abstraction separating messaging logic from network/BLE delivery."""

    @property
    @abstractmethod
    def transport_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def send_envelope(self, envelope: dict) -> dict:
        raise NotImplementedError

    @abstractmethod
    def capabilities(self) -> dict:
        raise NotImplementedError


class InternetTransport(MessageTransport):
    """Primary HTTPS / WebSocket transport backed by FastAPI."""

    @property
    def transport_name(self) -> str:
        return "internet_https_ws"

    def send_envelope(self, envelope: dict) -> dict:
        return {
            "accepted": True,
            "transport": self.transport_name,
            "message_id": envelope.get("message_id"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def capabilities(self) -> dict:
        return {
            "transport": self.transport_name,
            "active": True,
            "realtime_websocket": True,
            "offline_store_and_forward": True,
        }


class BluetoothTransport(MessageTransport):
    """
    Phase 7 experimental Bridgeline-inspired BLE store-and-forward transport abstraction.

    NOTE: This class implements the encrypted relay packet envelope, TTL decrement,
    and duplicate-suppression cache for future BLE GATT integration. Live multi-hop
    BLE radio mesh on physical Android hardware is NOT active in this backend process.
    """

    def __init__(self, relay_key: bytes, max_ttl: int = 5):
        self._relay_key = relay_key
        self._max_ttl = max_ttl
        self._seen_packet_ids: set[str] = set()

    @property
    def transport_name(self) -> str:
        return "ble_bridgeline_experimental"

    def build_encrypted_envelope(
        self,
        packet_id: str,
        sender_id: str,
        receiver_id: str,
        encrypted_payload_b64: str,
        ttl: int | None = None,
    ) -> dict:
        effective_ttl = max(1, min(ttl or self._max_ttl, self._max_ttl))
        sender_hash = hashlib.sha256(sender_id.encode("utf-8")).hexdigest()[:16]
        receiver_hash = hashlib.sha256(receiver_id.encode("utf-8")).hexdigest()[:16]
        created_ts = datetime.now(timezone.utc).isoformat()
        body = f"{packet_id}|{sender_hash}|{receiver_hash}|{encrypted_payload_b64}|{created_ts}"
        mac = hmac.new(self._relay_key, body.encode("utf-8"), hashlib.sha256).hexdigest()
        return {
            "packet_id": packet_id,
            "ttl": effective_ttl,
            "hop_count": 0,
            "sender_hash": sender_hash,
            "receiver_hash": receiver_hash,
            "ciphertext_b64": encrypted_payload_b64,
            "hmac_tag": mac,
            "created_ts": created_ts,
        }

    def accept_relay_packet(self, envelope: dict) -> tuple[bool, str, dict | None]:
        packet_id = envelope.get("packet_id", "")
        if not packet_id or packet_id in self._seen_packet_ids:
            return False, "duplicate_or_missing_packet_id", None

        ttl = int(envelope.get("ttl", 0))
        if ttl <= 0:
            return False, "ttl_expired", None

        body = (
            f"{packet_id}|{envelope.get('sender_hash','')}|{envelope.get('receiver_hash','')}|"
            f"{envelope.get('ciphertext_b64','')}|{envelope.get('created_ts','')}"
        )
        expected = hmac.new(self._relay_key, body.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, str(envelope.get("hmac_tag", ""))):
            return False, "invalid_hmac", None

        self._seen_packet_ids.add(packet_id)
        forwarded = dict(envelope)
        forwarded["ttl"] = ttl - 1
        forwarded["hop_count"] = int(envelope.get("hop_count", 0)) + 1
        return True, "accepted_for_relay", forwarded

    def send_envelope(self, envelope: dict) -> dict:
        return {
            "accepted": False,
            "transport": self.transport_name,
            "ble_mesh_active": False,
            "detail": "BLE hardware mesh radio requires Android physical-device GATT phase.",
        }

    def capabilities(self) -> dict:
        return {
            "transport": self.transport_name,
            "active": False,
            "envelope_ready": True,
            "multi_hop_verified": False,
        }
