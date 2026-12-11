"""Pilot executions are isolated; NOVA credentials, security settings and billing remain authoritative.

Only fixed, existing NOVA SQL statements are routed. No SQL or filesystem endpoint is exposed.
The production controller cannot discover/recover pilot tasks because they are in a different database.
"""
import json
import os
import re
import time

from .db import DB


class SynapseDB(DB):
    SHARED_TABLES = frozenset({"usage", "ledger", "sessions"})
    SQL_TABLE = re.compile(r"\b(FROM|JOIN|INTO|UPDATE)\s+(usage|ledger|sessions)\b", re.I)

    def __init__(self, path, production_path):
        if not os.path.isfile(production_path):
            raise ValueError("existing NOVA authority database is required")
        super().__init__(path)
        self.x("ATTACH DATABASE ? AS synapse_shared", (production_path,))
        self._catalog_cache = {}
        # A disjoint ID range also prevents inference token tags from colliding across controllers.
        if not self.one("SELECT id FROM tasks LIMIT 1"):
            self.x("INSERT OR IGNORE INTO sqlite_sequence(name,seq) VALUES('tasks',1000000000)")
            self.x("UPDATE sqlite_sequence SET seq=MAX(seq,1000000000) WHERE name='tasks'")
        if not super().kv_get("synapse_knowledge_seeded"):
            for table in ("knowledge", "knowledge_versions"):
                columns = [r["name"] for r in self.all(f"PRAGMA table_info({table})")]
                if columns:
                    quoted = ",".join('"'+c+'"' for c in columns)
                    self.x(f"INSERT OR IGNORE INTO {table}({quoted}) SELECT {quoted} FROM synapse_shared.{table}")
            super().kv_set("synapse_knowledge_seeded", {"at": time.time(), "source": "NOVA authority snapshot"})

    def _sql(self, sql):
        sql = self.SQL_TABLE.sub(lambda m: m[1]+" synapse_shared."+m[2], sql)
        # Preserve native routing evidence from production while adding pilot outcomes, without copying tasks.
        if "COUNT(*) AS n, SUM(CASE WHEN t.outcome" in sql and "FROM tasks t" in sql:
            sql = sql.replace("FROM tasks t", "FROM (SELECT id,created,outcome FROM tasks UNION ALL SELECT id,created,outcome FROM synapse_shared.tasks) t")
        return sql

    def x(self, sql, args=()):
        return super().x(self._sql(sql), args)

    def all(self, sql, args=()):
        return super().all(self._sql(sql), args)

    def one(self, sql, args=()):
        return super().one(self._sql(sql), args)

    @staticmethod
    def shared_key(key):
        return key.startswith("llm_") or key in {"admin_password", "admin_sessions", "github_token"}

    def kv_get(self, key, default=None):
        if self.shared_key(key):
            row = self.one("SELECT value FROM synapse_shared.kv WHERE key=?", (key,))
            return json.loads(row["value"]) if row else default
        return super().kv_get(key, default)

    def kv_get_shared(self, key, default=None):
        if self.shared_key(key):
            if key.startswith("llm_catalog_"):
                cached = self._catalog_cache.get(key)
                if cached and time.monotonic() - cached[0] < 15:
                    return cached[1]
                value = self.kv_get(key, default)
                self._catalog_cache[key] = (time.monotonic(), value)
                return value
            return self.kv_get(key, default)
        return super().kv_get_shared(key, default)

    def kv_set(self, key, value):
        if self.shared_key(key):
            self._catalog_cache.pop(key, None)
            self.x("INSERT INTO synapse_shared.kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
            return
        return super().kv_set(key, value)

    def settings_get(self):
        return {r["key"]: json.loads(r["value"]) for r in self.all("SELECT key,value FROM synapse_shared.settings")}

    def settings_put(self, values):
        for key, value in values.items():
            self.x("INSERT INTO synapse_shared.settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
