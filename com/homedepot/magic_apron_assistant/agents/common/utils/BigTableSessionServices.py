# services.py
from __future__ import annotations

import os
import re
import json
import time
import asyncio
import datetime
import threading

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    NUM_VERSION
)
import logging

from typing import Optional, Dict, List, Tuple
from google.cloud import bigtable
from google.cloud.bigtable import row_filters
from google.adk.sessions import Session, BaseSessionService
from google.adk.events import Event

# If you have a helper; otherwise you can use event.model_dump()
from .universal import adk_event_to_framework_mirror

logger = logging.getLogger(__name__)

# Fixed timestamp for "overwrite" semantics (meta/state)
BT_OVERWRITE_TS = datetime.datetime.fromtimestamp(0, tz=datetime.timezone.utc)

# ------------------------------------------------------------------------------
# Utilities
# ------------------------------------------------------------------------------

def _now_ts() -> float:
    return datetime.datetime.now().timestamp()

def _sanitize_row_key(row_key: str) -> str:
    if not row_key:
        return ""
    return re.sub(r"[^\w\-\.#]", "", str(row_key)) or re.sub(r"\W+", "", str(row_key))

def _rk(user_id: str, session_id: str) -> bytes:
    return _sanitize_row_key(f"{user_id}#{session_id}").encode("utf-8")

def _jsonable(obj):
    # Minimal walker for deques and non-serializable bits
    from langchain_core.messages import BaseMessage
    from langchain_core.messages.base import message_to_dict, messages_to_dict
    from collections import deque
    import numpy as np

    if isinstance(obj, BaseMessage):
        return message_to_dict(obj)
    if isinstance(obj, deque):
        return list(obj)
    if isinstance(obj, set):
        return list(obj)
    # Handle numpy integer types (int64, int32, etc.)
    if isinstance(obj, np.integer):
        return int(obj)
    # Handle numpy floating types (float64, float32, etc.)
    if isinstance(obj, np.floating):
        return float(obj)
    # Handle numpy boolean type
    if isinstance(obj, np.bool_):
        return bool(obj)
    # Handle numpy arrays
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_jsonable(v) for v in obj]
    return obj

def _bt_latest_value(row_obj, qualifier: str, column_family: str) -> Optional[str]:
    cells = row_obj.cells.get(column_family, {}).get(qualifier.encode(), [])
    if not cells:
        return None
    return cells[-1].value.decode("utf-8")

def _to_bytes(s: str) -> bytes:
    return s.encode("utf-8")

def _safe_commit_with_retry(row, operation_name="commit", max_retries=5):
    """
    Safely commit BigTable row with retry logic.
    """
    for attempt in range(max_retries):
        try:
            row.commit()
            if attempt > 0:
                logger.info(f"BigTable {operation_name} succeeded on attempt {attempt + 1}")
            return True
            
        except Exception as e:
            # Log the original error message with full details
            logger.info(f"BigTable {operation_name} attempt {attempt + 1} failed with error: {repr(e)}")
            
            if attempt == max_retries - 1:
                logger.error(f"BigTable {operation_name} failed after {max_retries} attempts. Original error: {repr(e)}")
                return False
            
            # Exponential backoff: 0.25s, 0.5s, 1s, 2s, 2.5s (capped)
            wait_time = 0.25 * min(2 ** attempt, 3)  # Cap at 3 seconds
            
            logger.warning(f"BigTable {operation_name} failed (attempt {attempt + 1}/{max_retries}), "
                         f"retrying in {wait_time}s. Original error: {repr(e)}")
            time.sleep(wait_time)

# ------------------------------------------------------------------------------
# Low-level Bigtable wrapper
# ------------------------------------------------------------------------------

class _BT:
    """
    Single-table / single-family helper focused on:
    Column family: 
        router_agent ma_ra_gadk
        - meta: meta              (overwrite)
        - state_snapshot: ss      (overwrite)
        - framework_session_data: fsd (append **one version per API call**, payload is {"events":[...]})

    ** Not an application-level bigtableutils; used for ADK session services with singleton pattern. **
    """
    _instance = None
    _lock = threading.Lock()
    
    # Add singleton pattern to avoid cold starting
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:  # thread lock
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        # Skip if already initialized
        if self._initialized:
            return
        
        # Column family
        self.COLUMN_FAMILY = "ma_ra_gadk"

        # Qualifiers (ADK-specific)
        self.Q_META = "meta"
        self.Q_STATE = "ss"
        self.Q_FRAMEWORK = "fsd"

        # Load MAA config
        self.config = ConfigurationManagerUtils.config_data
        self.bt_project_id = self.config.get('gcp').get('project')
        self.bt_instance_id = self.config.get('gcp').get('bigtable').get('instance_id')
        self.bt_table_id = self.config.get('gcp').get('bigtable').get('agent_interaction_details_table')
        self.bt_app_profile = self.config.get('gcp').get('bigtable').get('app_profile', 'microservices-app-profile')

        # Initialize BigTable client immediately (fails fast if config is wrong)
        self.client = bigtable.Client(project=self.bt_project_id, admin=False)
        self.instance = self.client.instance(instance_id=self.bt_instance_id)
        self.table = self.instance.table(table_id=self.bt_table_id, app_profile_id=self.bt_app_profile)

        self._initialized = True

        logger.info(f"[_BT] client initialized")

    def read_row(self, user_id: str, session_id: str, max_versions: Optional[int] = None):
        """
        Read a BigTable row with optional version limiting.
        
        Args:
            user_id: User identifier
            session_id: Session identifier
            max_versions: Maximum number of versions to retrieve for multi-version columns (fsd).
                        Single-version columns (meta, ss) are unaffected.
        
        Returns:
            BigTable row object or None if not found
        """
        row_key = _rk(user_id, session_id)
        
        if max_versions is not None and max_versions > 0:
            filter_ = row_filters.CellsColumnLimitFilter(max_versions)
            return self.table.read_row(row_key, filter_=filter_)
        
        return self.table.read_row(row_key)

    def find_latest_session(self, user_id: str, app_name: str) -> Optional[str]:
        """
        Find the most recently updated session for a given user and app_name.
        Returns the session_id or None if no sessions found.
        """
        try:
            # Read rows with prefix matching user_id
            prefix = _sanitize_row_key(f"{user_id}#").encode("utf-8")
            rows = self.table.read_rows(start_key=prefix, end_key=prefix + b'\xff')
            
            latest_session_id = None
            latest_timestamp = 0.0
            
            for row_key, row in rows.rows.items():
                # Extract meta to check app_name and timestamp
                raw_meta = _bt_latest_value(row, self.Q_META, self.COLUMN_FAMILY)
                if not raw_meta:
                    continue
                    
                try:
                    meta = json.loads(raw_meta)
                    # Check if this session belongs to the target app
                    if meta.get("ids", {}).get("app_name") != app_name:
                        continue
                    
                    # Get the last updated timestamp
                    updated_at = meta.get("timestamps", {}).get("updated_at", 0.0)
                    if updated_at > latest_timestamp:
                        latest_timestamp = updated_at
                        latest_session_id = meta.get("ids", {}).get("session_id")
                except Exception as e:
                    logger.warning(f"Error parsing meta for row {row_key}: {e}")
                    continue
            
            return latest_session_id
        except Exception as e:
            logger.error(f"Error finding latest session: {e}", exc_info=True)
            return None

    def init_row(self, *, app_name: str, user_id: str, session_id: str, initial_state: dict):
        now = _now_ts()
        meta = {
            "ids": {"app_name": app_name, "user_id": user_id, "session_id": session_id},
            "timestamps": {"created_at": now, "updated_at": now, "last_event_ts": 0.0},
            "event_count": 0,
        }
        row = self.table.direct_row(_rk(user_id, session_id))
        # Overwrite style (fixed timestamp)
        row.set_cell(self.COLUMN_FAMILY, _to_bytes(self.Q_META), json.dumps(meta).encode("utf-8"), timestamp=BT_OVERWRITE_TS)
        row.set_cell(self.COLUMN_FAMILY, _to_bytes(self.Q_STATE), json.dumps(_jsonable(initial_state or {})).encode("utf-8"), timestamp=BT_OVERWRITE_TS)
        _safe_commit_with_retry(row, operation_name="init_row")

    def write_meta(self, *, user_id: str, session_id: str, meta: dict):
        row = self.table.direct_row(_rk(user_id, session_id))
        row.set_cell(self.COLUMN_FAMILY, _to_bytes(self.Q_META), json.dumps(meta).encode("utf-8"), timestamp=BT_OVERWRITE_TS)
        _safe_commit_with_retry(row, operation_name="write_meta")

    def read_meta(self, *, user_id: str, session_id: str) -> dict:
        row = self.read_row(user_id, session_id)
        if not row:
            return {}
        raw = _bt_latest_value(row, self.Q_META, self.COLUMN_FAMILY)
        try:
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def write_state_snapshot(self, *, user_id: str, session_id: str, state: dict):
        """Overwrite (no version buildup)."""
        row = self.table.direct_row(_rk(user_id, session_id))
        row.set_cell(
            self.COLUMN_FAMILY,
            _to_bytes(self.Q_STATE),
            json.dumps(_jsonable(state or {})).encode("utf-8"),
            timestamp=BT_OVERWRITE_TS,
        )
        _safe_commit_with_retry(row, operation_name="write_state_snapshot")

    def write_framework_batch(self, *, user_id: str, session_id: str, events: List[dict], version_dt: datetime.datetime):
        """
        Write **one** version under Q_FRAMEWORK containing {"events":[...]} for the whole API call.
        'version_dt' is fixed (first-event time) so this API call = 1 BT version.
        """
        row = self.table.direct_row(_rk(user_id, session_id))
        payload = {"events": _jsonable(events)}
        row.set_cell(
            self.COLUMN_FAMILY,
            _to_bytes(self.Q_FRAMEWORK),
            json.dumps(payload).encode("utf-8"),
            timestamp=version_dt,
        )
        _safe_commit_with_retry(row, operation_name="write_framework_batch")
    
    def parse_row_state_and_events(self, row, k: int) -> Tuple[dict, List[dict]]:
        """
        Parse state and events from an already-fetched BT row object.
        
        Args:
            row: BigTable row object
            k: Number of recent events to return
            
        Returns:
            Tuple of (state_dict, events_list)
        """
        if not row:
            return {}, []
        
        # Extract state
        raw_state = _bt_latest_value(row, self.Q_STATE, self.COLUMN_FAMILY)
        state = json.loads(raw_state) if raw_state else {}

        # Get all cells (versions) for framework_session_data column
        cells = row.cells.get(self.COLUMN_FAMILY, {}).get(_to_bytes(self.Q_FRAMEWORK), [])

        if not cells:
            return state, []

        # Sort cells by timestamp (oldest to newest) - BigTable returns them in reverse timestamp order
        cells_sorted = sorted(cells, key=lambda c: c.timestamp)
        
        # Take last k turns (most recent k versions)
        last_k_turns = cells_sorted[-k:] if len(cells_sorted) > k else cells_sorted

        # Extract and concatenate events from all turns in chronological order
        all_events: List[dict] = []
        
        for cell in last_k_turns:
            try:
                payload = json.loads(cell.value.decode("utf-8"))
                
                # Handle new format: {"events": [...]}
                if "events" in payload and isinstance(payload["events"], list):
                    all_events.extend(payload["events"])
                
                # Handle legacy format: {"event": {...}}
                elif "event" in payload and isinstance(payload["event"], dict):
                    all_events.append(payload["event"])
                
            except Exception as e:
                logger.warning(f"Error parsing cell value: {e}")
                continue

        return state, all_events

# ------------------------------------------------------------------------------
# High-level ADK Session Service
# ------------------------------------------------------------------------------

class BigTableSessionService(BaseSessionService):
    """
    ADK column qualifier behavior:
      - framework_session_data: **one BT version per API call** (payload {"events":[...]})
      - state_snapshot: **overwrite** (fixed timestamp)
      - meta: **overwrite** (fixed timestamp); increment event_count **per API call** (on flush)
    """
    def __init__(self):
        self._bt = _BT()
        self.DEFAULT_EVENT_WINDOW = NUM_VERSION
        # In-flight batch per session: { key: {"events": [], "first_dt": datetime } }
        self._inflight_batches: Dict[str, Dict[str, object]] = {}

    def _batch_key(self, user_id: str, session_id: str) -> str:
        return f"{user_id}#{session_id}"

    async def get_session(
        self, *, app_name: str, user_id: str, session_id: Optional[str], config=None
    ) -> Optional[Session]:
        """
        Get a session by ID, or find the most recent session if ID is None.
        This enables sub-agents to reuse parent agent sessions.
        BigTable row key format: user_id#session_id

        Args:
            app_name: Application name
            user_id: User identifier
            session_id: Optional session identifier

        Returns:
            Session object or None if not found.
        """
        # If no session_id provided, find the latest session for this user/app (edge case; should never happen)
        effective_session_id = session_id
        if effective_session_id is None:
            logger.info(f"[BigTableSessionService] No session_id provided, looking for latest session for user={user_id}, app={app_name}")
            effective_session_id = await asyncio.to_thread(
                self._bt.find_latest_session, user_id, app_name
            )
            if effective_session_id:
                logger.info(f"[BigTableSessionService] Found latest session: {effective_session_id}")
            else:
                logger.info(f"[BigTableSessionService] No existing session found for user={user_id}, app={app_name}")
                return None
        
        # Read from BigTable
        start = time.time()
        row = await asyncio.to_thread(self._bt.read_row, user_id=user_id, session_id=effective_session_id, max_versions=self.DEFAULT_EVENT_WINDOW)
        end = time.time()
        logger.info(f"[BigTableSessionService] BigTable read_row took {end - start:.3f} seconds for session {effective_session_id}")
        if not row:
            logger.info(f"[BigTableSessionService] Session {effective_session_id} not found in BigTable")
            return None
        
        # Reconstruct state and events from last k versions
        state, evt_dicts = self._bt.parse_row_state_and_events(row, k=self.DEFAULT_EVENT_WINDOW)

        reconstructed: List[Event] = []
        for e in evt_dicts:
            try:
                reconstructed.append(Event.model_validate(e))
            except Exception:
                reconstructed.append(
                    Event(
                        id=e.get("id"), 
                        timestamp=e.get("timestamp"), 
                        author=e.get("author")
                    )
                )
        last_ts = reconstructed[-1].timestamp if reconstructed else 0.0

        session = Session(
            app_name=app_name,
            user_id=user_id,
            id=effective_session_id,
            state=state or {},
            events=reconstructed,
            last_update_time=last_ts,
        )
        logger.info(f"[BigTableSessionService] Loaded session {effective_session_id} with {len(reconstructed)} events")
        return session

    async def create_session(
        self, *, app_name: str, user_id: str, state: Optional[dict] = None, session_id: Optional[str] = None
    ) -> Session:
        import uuid
        sid = session_id or str(uuid.uuid4())

        logger.info(f"[BigTableSessionService] Creating new session with row_key: {user_id}#{sid}, app={app_name}")

        await asyncio.to_thread(
            self._bt.init_row, 
            app_name=app_name, 
            user_id=user_id, 
            session_id=sid, 
            initial_state=state or {}
        )

        session = Session(
            app_name=app_name, 
            user_id=user_id, 
            id=sid, 
            state=state or {}, 
            events=[], 
            last_update_time=0.0
        )
        return session

    async def append_event(self, session: Session, event: Event) -> Event:
        """
        Pipeline:
          1) Merge state_delta into session.state
          2) Accumulate mirrored event in in-flight batch (per API call)
          3) Overwrite state_snapshot (latest state)
          4) If end-of-call event -> flush batch as one {"events":[...]} version + overwrite meta (event_count += 1)
        """
        # 1) Merge state delta
        if getattr(event, "actions", None) and getattr(event.actions, "state_delta", None):
            try:
                delta = _jsonable(event.actions.state_delta)
                if isinstance(delta, dict):
                    session.state.update(delta)
            except Exception as e:
                logger.warning(f"[BigTableSessionService] Error merging state delta: {e}")

        # Mirror event (for storage)
        try:
            event_mirror = adk_event_to_framework_mirror(event)
        except Exception:
            event_mirror = {
                "id": getattr(event, "id", None),
                "timestamp": getattr(event, "timestamp", None),
                "author": getattr(event, "author", None),
                "invocation_id": getattr(event, "invocation_id", None),
                "content": getattr(event, "content", None),
                "actions": getattr(event, "actions", None),
            }
        if not event_mirror.get("timestamp"):
            event_mirror["timestamp"] = getattr(event, "timestamp", _now_ts())

        # 2) Accumulate in current batch
        key = self._batch_key(session.user_id, session.id)
        batch = self._inflight_batches.get(key)
        if batch is None:
            first_dt = datetime.datetime.fromtimestamp(
                float(event_mirror["timestamp"]), 
                tz=datetime.timezone.utc
            )
            batch = {"events": [], "first_dt": first_dt}
            self._inflight_batches[key] = batch
        batch["events"].append(event_mirror)

        # Track in-memory
        session.events.append(event)
        session.last_update_time = event.timestamp

        # 3) Persist latest state snapshot (overwrite)
        await asyncio.to_thread(
            self._bt.write_state_snapshot,
            user_id=session.user_id,
            session_id=session.id,
            state=session.state,
        )

        # Determine end-of-call
        is_end_of_call = (
            getattr(event, "author", None) == "system"
            and getattr(event, "invocation_id", None) == "finalize_session_state"
        )

        if is_end_of_call:
            # 4a) Flush one batch version for this API call
            events_list = list(batch["events"])  # copy for safety
            first_dt: datetime.datetime = batch["first_dt"]
            
            logger.info(f"[BigTableSessionService] Flushing batch with {len(events_list)} events for session {session.id}")
            
            await asyncio.to_thread(
                self._bt.write_framework_batch,
                user_id=session.user_id,
                session_id=session.id,
                events=events_list,
                version_dt=first_dt,
            )

            # 4b) Overwrite meta; increment event_count per API call
            meta = await asyncio.to_thread(
                self._bt.read_meta, 
                user_id=session.user_id, 
                session_id=session.id
            ) or {}
            
            meta.setdefault("ids", {
                "app_name": session.app_name, 
                "user_id": session.user_id, 
                "session_id": session.id
            })
            meta.setdefault("timestamps", {})
            meta["timestamps"]["updated_at"] = event_mirror["timestamp"]
            meta["timestamps"]["last_event_ts"] = event_mirror["timestamp"]
            meta["timestamps"].setdefault("created_at", first_dt.timestamp())
            meta["event_count"] = int(meta.get("event_count", 0)) + 1

            await asyncio.to_thread(
                self._bt.write_meta,
                user_id=session.user_id,
                session_id=session.id,
                meta=meta,
            )

            # Close batch
            self._inflight_batches.pop(key, None)
            logger.info(f"[BigTableSessionService] Batch flushed, event_count now: {meta['event_count']}")

        return session

    async def delete_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        """Delete a session (not implemented yet)."""
        logger.warning(f"[BigTableSessionService] delete_session not implemented for session {session_id}")
        return None

    async def list_sessions(self, *, app_name: str, user_id: str) -> dict:
        """List sessions for a user (not implemented yet)."""
        logger.warning(f"[BigTableSessionService] list_sessions not implemented for user {user_id}")
        return {"sessions": []}