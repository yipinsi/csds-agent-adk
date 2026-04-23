from __future__ import annotations
from typing import List
import hashlib
import re
import json
import pickle
import logging

from google.cloud import bigtable
from google.cloud.bigtable.row import DirectRow
from google.api_core.exceptions import NotFound

from langchain_core.messages.ai import AIMessage
from langchain_core.messages.base import BaseMessage
from langchain_core.messages.human import HumanMessage
from langchain_core.messages.tool import ToolMessage
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)

class MemoryUtils:
    """Persist and retrieve chat histories in Google Cloud Bigtable."""
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(
        self,
        project: str = "hd-srch-dev",
        instance_id: str = "intent-search-platform",
        table_id: str = "memory_details",
        *,
        column_family: str = "lg",
        column: str = "chat_history",
        create_table_if_missing: bool = True,
    ) -> None:
        if not hasattr(self, "_initialized"):
            if not ConfigurationManagerUtils.config_data:
                raise ValueError("ConfigurationManagerUtils is not initialized. Call initialize() before using BigTableUtils.")

            self.config = ConfigurationManagerUtils.config_data
            self.project = self.config.get('gcp').get('project')
            self.instance_id =  self.config.get('gcp').get('bigtable').get('instance_id')
            self.table_id = table_id
            self.column_family = column_family
            self.column = column.encode()
            self.client = bigtable.Client(project=self.project, admin=True)
            self.instance = self.client.instance(self.instance_id)
            self.table = self.instance.table(self.table_id)

            if create_table_if_missing:
                self._ensure_table_and_cf()

            if MemoryUtils._instance is None:
                MemoryUtils._instance = self
            self._initialized = True  # Mark the instance as initialized
            logger.info("MemoryUtils initialized successfully.")

    # ---------------------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------------------
    def _ensure_table_and_cf(self) -> None:
        """Create table / column‑family if they are missing (idempotent)."""
        try:
            if not self.table.exists():
                self.table.create()
        except NotFound:
            # Instance probably doesn't exist or no perms; surface the error
            raise

        families = self.table.list_column_families()
        if self.column_family not in families:
            self.table.create_column_family(self.column_family)

    @staticmethod
    def _row_key(user_id: str, session_id: str) -> bytes:
        """Build the Bigtable row-key:  userid#sessionid  (binary)."""
        return f"{user_id}#{session_id}".encode()

    @staticmethod
    def sanitize_row_key(row_key):
        """
        Sanitize row key to ensure it's safe for BigTable.
        """
        if not row_key:
            return None

        # Convert to string if not already
        key_str = str(row_key)

        # Remove Unicode replacement characters and other problematic characters
        # Keep alphanumeric, hyphens, underscores, and dots
        sanitized = re.sub(r'[^\w\-\.]', '', key_str)

        # Ensure it's not empty after sanitization
        if not sanitized:
            # Fallback to a hash of the original if completely sanitized away
            sanitized = hashlib.md5(key_str.encode('utf-8', errors='ignore')).hexdigest()

        return sanitized

    @staticmethod
    def write_messages(user_id: str, session_id: str, chat_history: List[Any]) -> None:
        try:
            """Persist *chat_history* (any JSON-serialisable list) under userid#sessionid."""
            if chat_history is None:
                raise ValueError("chat_history cannot be None")

            inst = MemoryUtils._require_instance()
            row_key = MemoryUtils._row_key(user_id, session_id)
            # payload = json.dumps(chat_history).encode()  # ← opaque list
            chat_history_payload = pickle.dumps(chat_history)

            row: DirectRow = inst.table.direct_row(row_key)
            row.set_cell(inst.column_family, inst.column, chat_history_payload)
            row.commit()

            logger.info(f"Data inserted successfully into MemoryUtils Table for {session_id}.")

        except Exception as e:
            logger.exception(f"Exception in write_messages in MemoryUtils for {session_id} : {e} ", exc_info=True)

    # READ ─────────────────────────────────────────────────────────────
    @staticmethod
    def read_messages(user_id: str, session_id: str) -> List[Any]:
        try:
            """Fetch and return the stored list (or [] if nothing there)."""
            inst = MemoryUtils._require_instance()
            row = inst.table.read_row(MemoryUtils._row_key(user_id, session_id))
            if row is None:
                return []

            cf_map = row.cells.get(inst.column_family, {})
            qualifier_cells = cf_map.get(inst.column, [])
            if not qualifier_cells:
                return []

            latest_cell = qualifier_cells[0]
            # return json.loads(latest_cell.value)
            logger.info(f"Data read successfully from MemoryUtils Table for {session_id}.")
            return pickle.loads(latest_cell.value)

        except Exception as e:
            logger.exception(f"Exception in read_messages in MemoryUtils for {session_id} : {e} ", exc_info=True)

    # READ ─────────────────────────────────────────────────────────────
    @staticmethod
    def read_messages_with_version(user_id: str, session_id: str, num_versions=5):
        try:
            """Fetch and return the stored list (or [] if nothing there)."""
            inst = MemoryUtils._require_instance()
            row = inst.table.read_row(MemoryUtils._row_key(user_id, session_id))
            if row is None:
                return []

            row_data = {}
            for column_family, cells in row.cells.items():
                row_data[column_family] = {}
                for column, cell_values in cells.items():
                    # Limit the number of versions to num_versions
                    # limited_cells = cell_values[:int(num_versions)]
                    limited_cells = list(reversed(cell_values[:int(num_versions)]))
                    row_data[column_family][column.decode('utf-8')] = [
                        {
                            "value": pickle.loads(cell.value),
                            "timestamp": cell.timestamp.timestamp()
                        }
                        for cell in limited_cells
                    ]

            return row_data

        except Exception as e:
            logger.exception(f"Exception in read_messages in MemoryUtils for {session_id} : {e} ", exc_info=True)
            return {}

    @staticmethod
    def _require_instance() -> "MemoryUtils":
        if MemoryUtils._instance is None:
            raise RuntimeError(
                "MemoryUtils singleton not configured. Instantiate MemoryUtils() "
                "once at startup or hold a reference and call instance methods "
                "directly."
            )
        return MemoryUtils._instance