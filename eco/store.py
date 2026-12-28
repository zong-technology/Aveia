import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .clock import now
from .reminders import ReminderChanged, quiet_hours_active, reminder_window
from .security import Vault, key_directory, private_file
from .settings import TaskDetails

TASK_TOOL_SETTING = "task_tool_permission"
TASK_TOOL_DISABLED = "待办提议权限已关闭，请在系统设置开启后再试"
TASK_TOOL_CHANGED = "待办提议权限已变更，请重新授权该条消息"


class ProposalExecutionFailed(Exception):
    """A failed write or verification left the proposal pending."""


def data_directory() -> Path:
    default = (
        Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ECO"
        if os.name == "nt" else Path.home() / ".local" / "share" / "eco"
    )
    return Path(os.getenv("ECO_DATA_DIR") or default).expanduser().resolve()


class ProposalDecided(Exception):
    def __init__(self, proposal):
        self.proposal = proposal


class TaskToolPermissionDenied(PermissionError):
    pass


class Store:
    def __init__(self, directory: Path):
        key_directory(directory)
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.database = directory / "eco.sqlite3"
        for suffix in ("", "-wal", "-shm", "-journal"):
            private_file(directory / ("eco.sqlite3" + suffix))
        self.database.touch(mode=0o600, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS providers (
                    id TEXT PRIMARY KEY, config TEXT NOT NULL, secret BLOB
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id)
                );
                CREATE INDEX IF NOT EXISTS messages_conversation
                    ON messages(conversation_id, id);
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, content TEXT NOT NULL,
                    source TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    importance INTEGER NOT NULL, confidence REAL NOT NULL,
                    sensitivity TEXT NOT NULL, active INTEGER NOT NULL,
                    normalized TEXT NOT NULL, subject TEXT,
                    UNIQUE(kind, normalized)
                );
                CREATE TABLE IF NOT EXISTS usage (
                    id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL, model TEXT NOT NULL,
                    input_tokens INTEGER, output_tokens INTEGER, status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, event TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, notes TEXT NOT NULL,
                    due_on TEXT, completed_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    remind_at TEXT, reminded_at TEXT, notification_sent_at TEXT,
                    reminder_repeat TEXT, reminder_timezone TEXT,
                    reminder_paused INTEGER NOT NULL DEFAULT 0, reminder_revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS task_proposals (
                    id TEXT PRIMARY KEY,
                    message_id INTEGER NOT NULL UNIQUE REFERENCES messages(id),
                    details TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('awaiting_approval', 'succeeded', 'cancelled')),
                    task_id TEXT, decided_at TEXT, revoked INTEGER NOT NULL DEFAULT 0
                );
            """)
            connection.execute("BEGIN IMMEDIATE")
            saved = connection.execute("SELECT value FROM settings WHERE name='key_slot'").fetchone()
            secrets = [row[0] for row in connection.execute("SELECT secret FROM providers WHERE secret IS NOT NULL")]
            slot = json.loads(saved[0]) if saved else uuid4().hex
            self.vault = Vault(directory, slot=slot, ciphertexts=secrets, migrate=not saved)
            if not saved:
                self._write_setting(connection, "key_slot", self.vault.slot)
            task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(tasks)")}
            for column, definition in {
                "remind_at": "TEXT", "reminded_at": "TEXT", "notification_sent_at": "TEXT",
                "reminder_repeat": "TEXT", "reminder_timezone": "TEXT",
                "reminder_paused": "INTEGER NOT NULL DEFAULT 0", "reminder_revision": "INTEGER NOT NULL DEFAULT 0",
            }.items():
                if column not in task_columns:
                    connection.execute(f"ALTER TABLE tasks ADD COLUMN {column} {definition}")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS tasks_active_reminders ON tasks(julianday(remind_at)) "
                "WHERE completed_at IS NULL AND remind_at IS NOT NULL AND reminder_paused=0"
            )
            proposal_columns = {row["name"] for row in connection.execute("PRAGMA table_info(task_proposals)")}
            for column, definition in {
                "revoked": "INTEGER NOT NULL DEFAULT 0", "expired": "INTEGER NOT NULL DEFAULT 0",
                "verified": "INTEGER NOT NULL DEFAULT 0", "permission_revision": "INTEGER",
            }.items():
                if column not in proposal_columns:
                    connection.execute(f"ALTER TABLE task_proposals ADD COLUMN {column} {definition}")
            if "permission_revision" not in proposal_columns:
                policy = self._read_task_tool_permission(connection)
                if policy["enabled"]:
                    connection.execute(
                        "UPDATE task_proposals SET permission_revision=? WHERE status='awaiting_approval'",
                        (policy["revision"],),
                    )
            if "proposal_id" not in {row["name"] for row in connection.execute("PRAGMA table_info(audit)")}:
                connection.execute("ALTER TABLE audit ADD COLUMN proposal_id TEXT")
            connection.execute("CREATE INDEX IF NOT EXISTS proposal_events ON audit(proposal_id)")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS pending_proposals ON task_proposals(message_id) "
                "WHERE status='awaiting_approval'"
            )

        self.vault.finish_migration()

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def rows(self, command, parameters=()):
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(command, parameters)]

    def setting(self, name, default=None):
        rows = self.rows("SELECT value FROM settings WHERE name=?", (name,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, name, value):
        with self.connect() as connection:
            self._write_setting(connection, name, value)

    @staticmethod
    def _write_setting(connection, name, value):
        connection.execute(
            "INSERT INTO settings VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
            (name, json.dumps(value, ensure_ascii=False)),
        )

    def providers(self):
        return [
            {"id": row["id"], **json.loads(row["config"]), "has_key": bool(row["has_key"])}
            for row in self.rows("SELECT id, config, secret IS NOT NULL AS has_key FROM providers ORDER BY rowid")
        ]

    def provider(self, provider_id):
        rows = self.rows("SELECT config, secret FROM providers WHERE id=?", (provider_id,))
        if not rows:
            return None
        row = rows[0]
        return json.loads(row["config"]), self.vault.decrypt(row["secret"])

    def provider_credentials(self):
        rows = self.rows("SELECT secret FROM providers WHERE secret IS NOT NULL")
        return {self.vault.decrypt(row["secret"]) for row in rows if row["secret"]}

    def save_provider(self, provider_id, config, secret, clear_key):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT config, secret FROM providers WHERE id=?", (provider_id,)).fetchone()
            if existing and secret is None and not clear_key:
                if json.loads(existing["config"])["base_url"] != config["base_url"]:
                    raise ValueError("更换 API 地址时，请重新输入密钥或选择清除密钥")
                encrypted = existing["secret"]
            else:
                encrypted = self.vault.encrypt(secret) if secret else None
            connection.execute(
                "INSERT INTO providers VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET config=excluded.config, secret=excluded.secret",
                (provider_id, json.dumps(config, ensure_ascii=False), encrypted),
            )

    def create_conversation(self):
        record = {"id": uuid4().hex, "title": "新会话", "updated_at": now()}
        with self.connect() as connection:
            connection.execute("INSERT INTO conversations VALUES (:id, :title, :updated_at)", record)
        return record

    def conversations(self):
        return self.rows("SELECT * FROM conversations ORDER BY updated_at DESC, rowid DESC")

    def messages(self, conversation_id, before=None, limit=100, context=False):
        condition = " AND status='complete' AND content<>''" if context else ""
        items = list(reversed(self.rows(
            f"""SELECT id, role, content, status, created_at FROM messages
                WHERE conversation_id=? AND (? IS NULL OR id < ?){condition}
                ORDER BY id DESC LIMIT ?""",
            (conversation_id, before, before, limit),
        )))
        if not context and items:
            by_id = {item["id"]: item for item in items}
            placeholders = ",".join("?" for _ in by_id)
            with self.connect() as connection:
                self._expire_proposals(connection, now())
                for row in connection.execute(
                    f"SELECT * FROM task_proposals WHERE message_id IN ({placeholders})", tuple(by_id),
                ):
                    by_id[row["message_id"]]["task_proposal"] = self._task_proposal_view(row)
        return items

    def append_message(self, conversation_id, role, content, status="complete"):
        with self.connect() as connection:
            return self._append_message(connection, conversation_id, role, content, status, now())

    def _append_message(self, connection, conversation_id, role, content, status, timestamp):
        cursor = connection.execute(
            "INSERT INTO messages(conversation_id, role, content, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (conversation_id, role, content, status, timestamp),
        )
        title = " ".join(content.split())[:44] if role == "user" else None
        connection.execute(
            """UPDATE conversations SET updated_at=?,
               title=CASE WHEN title='新会话' THEN COALESCE(?,title) ELSE title END WHERE id=?""",
            (timestamp, title, conversation_id),
        )
        return cursor.lastrowid

    def record_usage(self, provider_id, model, usage, status):
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO usage(provider_id, model, input_tokens, output_tokens, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (provider_id, model, usage[0], usage[1], status, now()),
            )

    def audit(self, event):
        with self.connect() as connection:
            connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)", (event, now()))

    def audit_plan_event(self, plan_id, event, *, history=None):
        """Check the stored prefix and new event together before committing."""
        timestamp = now()
        with self.connect() as connection:
            self._proposal_audit(connection, event, plan_id, timestamp)
            if history is not None:
                rows = connection.execute("SELECT event, created_at FROM audit WHERE proposal_id=? ORDER BY id", (plan_id,))
                if [tuple(row) for row in rows] != [*history, (event, timestamp)]:
                    raise sqlite3.IntegrityError("工具计划审计不完整")
        return event, timestamp

    def tasks(self):
        reference = datetime.fromisoformat(now())
        return [self._task_view(row, reference) for row in self.rows("""
            SELECT * FROM tasks ORDER BY completed_at IS NOT NULL,
                CASE WHEN completed_at IS NULL THEN due_on IS NULL END,
                CASE WHEN completed_at IS NULL THEN due_on END, updated_at DESC, rowid DESC
        """)]

    def create_task(self, details):
        with self.connect() as connection:
            timestamp = now()
            item = self._insert_task(connection, details, timestamp)
            connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)", ("task.created", timestamp))
            return self._task_view(item, datetime.fromisoformat(timestamp))

    def _insert_task(self, connection, details, timestamp):
        with closing(connection.execute(
            """INSERT INTO tasks(id, title, notes, due_on, created_at, updated_at, remind_at, reminder_repeat, reminder_timezone)
               VALUES (:id, :title, :notes, :due_on, :timestamp, :timestamp, :remind_at, :reminder_repeat, :reminder_timezone)
               RETURNING *""",
            {"reminder_repeat": None, "reminder_timezone": None, **details, "id": uuid4().hex, "timestamp": timestamp},
        )) as cursor:
            inserted = cursor.fetchone()
            if inserted is None:
                raise sqlite3.IntegrityError("未写入待办")
            return dict(inserted)

    @staticmethod
    def _read_task_tool_permission(connection):
        row = connection.execute("SELECT value FROM settings WHERE name=?", (TASK_TOOL_SETTING,)).fetchone()
        return json.loads(row["value"]) if row else {"enabled": False, "revision": 0}

    @staticmethod
    def _pending_proposal_count(connection):
        return connection.execute("SELECT count(*) FROM task_proposals WHERE status='awaiting_approval'").fetchone()[0]

    @staticmethod
    def _proposal_audit(connection, event, proposal_id, timestamp):
        values = (event, proposal_id, timestamp)
        cursor = connection.execute("INSERT INTO audit(event, proposal_id, created_at) VALUES (?, ?, ?)", values)
        if cursor.rowcount != 1 or not connection.execute(
            "SELECT 1 FROM audit WHERE id=? AND event=? AND proposal_id=? AND created_at=?",
            (cursor.lastrowid, *values),
        ).fetchone():
            raise sqlite3.IntegrityError("未能核实提议审计")

    def _expire_proposals(self, connection, timestamp):
        # Use the original message time even after upgrade or restart. Recheck
        # pending status under the write lock in case a concurrent decision won.
        due = """SELECT p.id FROM task_proposals p JOIN messages m ON m.id=p.message_id
                 WHERE p.status='awaiting_approval'
                 AND COALESCE(julianday(m.created_at), 0) <= julianday(?) - 1"""
        if connection.execute(due, (timestamp,)).fetchone() is None:
            return
        expired = connection.execute(
            f"""UPDATE task_proposals SET status='cancelled', expired=1, decided_at=?
                WHERE status='awaiting_approval' AND id IN ({due}) RETURNING id""",
            (timestamp, timestamp),
        ).fetchall()
        for row in expired:
            self._proposal_audit(connection, "tool.task_expired", row["id"], timestamp)

    def task_tool_permission(self):
        with self.connect() as connection:
            self._expire_proposals(connection, now())
            if not connection.in_transaction:
                connection.execute("BEGIN")
            policy = self._read_task_tool_permission(connection)
            return {"enabled": policy["enabled"], "pending_count": self._pending_proposal_count(connection)}

    def task_tool_revision(self):
        with self.connect() as connection:
            policy = self._read_task_tool_permission(connection)
            return policy["revision"] if policy["enabled"] else None

    def set_task_tool_permission(self, enabled):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            policy = self._read_task_tool_permission(connection)
            timestamp = now()
            self._expire_proposals(connection, timestamp)
            if policy["enabled"] != enabled:
                self._write_setting(connection, TASK_TOOL_SETTING, {"enabled": enabled, "revision": policy["revision"] + 1})
                event = "tool.task_permission_enabled" if enabled else "tool.task_permission_disabled"
                connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)", (event, timestamp))
            revoked_count = 0
            if not enabled or not policy["enabled"]:
                # Also invalidate orphaned pre-permission proposals on first enable.
                revoked = connection.execute("""
                    UPDATE task_proposals SET status='cancelled', revoked=1, decided_at=?
                    WHERE status='awaiting_approval' RETURNING id
                """, (timestamp,)).fetchall()
                revoked_count = len(revoked)
                for row in revoked:
                    self._proposal_audit(connection, "tool.task_revoked", row["id"], timestamp)
                if revoked_count:
                    connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)",
                                       ("tool.task_proposals_revoked", timestamp))
            return {"enabled": enabled, "pending_count": self._pending_proposal_count(connection), "revoked_count": revoked_count}

    @staticmethod
    def _task_proposal_view(row):
        return {
            "id": row["id"], "status": row["status"], "details": json.loads(row["details"]),
            "expired": bool(row["expired"]), "verified": bool(row["verified"]),
            "task_id": row["task_id"], "decided_at": row["decided_at"], "revoked": bool(row["revoked"]),
        }

    def propose_task(self, conversation_id, details, revision):
        proposal_id = uuid4().hex
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            policy = self._read_task_tool_permission(connection)
            if not policy["enabled"] or revision != policy["revision"]:
                raise TaskToolPermissionDenied(TASK_TOOL_CHANGED)
            timestamp = now()
            message_id = self._append_message(connection, conversation_id, "assistant", "", "complete", timestamp)
            connection.execute(
                """INSERT INTO task_proposals(id, message_id, details, permission_revision, status)
                   VALUES (?, ?, ?, ?, 'awaiting_approval')""",
                (proposal_id, message_id, json.dumps(details, ensure_ascii=False), revision),
            )
            self._proposal_audit(connection, "tool.task_proposed", proposal_id, timestamp)
        return proposal_id

    @staticmethod
    def _owned_proposal(connection, conversation_id, proposal_id):
        row = connection.execute(
            """SELECT p.* FROM task_proposals p JOIN messages m ON m.id=p.message_id
               WHERE p.id=? AND m.conversation_id=? AND m.role='assistant' AND m.status='complete'""",
            (proposal_id, conversation_id),
        ).fetchone()
        if row is None:
            raise LookupError("待办提议不存在")
        return row

    def task_proposal(self, conversation_id, proposal_id):
        with self.connect() as connection:
            self._expire_proposals(connection, now())
            return self._task_proposal_view(self._owned_proposal(connection, conversation_id, proposal_id))

    def _execute_proposal(self, connection, row, timestamp):
        # Validate the saved shape again. Model proposals cannot add recurring reminders.
        details = TaskDetails.model_validate_json(row["details"], strict=True).model_dump(mode="json")
        if details != json.loads(row["details"]):
            raise ProposalExecutionFailed
        return self._insert_task(connection, details, timestamp)["id"]

    def _verify_created_task(self, connection, task_id, details, timestamp):
        # RETURNING precedes AFTER triggers. Verify after the decision and audit writes too.
        expected = {**details, "completed_at": None, "reminder_repeat": None, "reminder_timezone": None,
                    "reminded_at": None, "notification_sent_at": None, "reminder_revision": 0,
                    "reminder_paused": 0, "created_at": timestamp, "updated_at": timestamp}
        saved = self._get_task(connection, task_id)
        if any(saved[field] != value for field, value in expected.items()):
            raise ProposalExecutionFailed

    def decide_task_proposal(self, conversation_id, proposal_id, action):
        target = {"approve": "succeeded", "reject": "cancelled"}[action]
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            timestamp = now()
            self._expire_proposals(connection, timestamp)
            row = self._owned_proposal(connection, conversation_id, proposal_id)
            proposal = self._task_proposal_view(row)
            if proposal["status"] == target:
                return proposal
            if proposal["status"] == "awaiting_approval":
                task_id = None
                if target == "succeeded":
                    policy = self._read_task_tool_permission(connection)
                    if not policy["enabled"]:
                        raise TaskToolPermissionDenied(TASK_TOOL_DISABLED)
                    if row["permission_revision"] != policy["revision"] or row["revoked"] or row["expired"]:
                        raise TaskToolPermissionDenied(TASK_TOOL_CHANGED)
                connection.execute("SAVEPOINT decision")
                try:
                    if target == "succeeded":
                        task_id = self._execute_proposal(connection, row, timestamp)
                    connection.execute(
                        "UPDATE task_proposals SET status=?, task_id=?, decided_at=?, verified=? WHERE id=?",
                        (target, task_id, timestamp, bool(task_id), proposal_id),
                    )
                    event = "tool.task_created" if task_id else "tool.task_rejected"
                    self._proposal_audit(connection, event, proposal_id, timestamp)
                    if task_id is not None:
                        self._verify_created_task(connection, task_id, proposal["details"], timestamp)
                    result = self._task_proposal_view(self._owned_proposal(connection, conversation_id, proposal_id))
                    if result != {**proposal, "status": target, "task_id": task_id,
                                  "decided_at": timestamp, "verified": bool(task_id)}:
                        raise ProposalExecutionFailed
                    return result
                except (ProposalExecutionFailed, sqlite3.Error, LookupError, ValueError):
                    connection.execute("ROLLBACK TO decision")
                    self._proposal_audit(connection, "tool.decision_failed", proposal_id, timestamp)
        # Raise only after the expiration or failure audit has committed.
        if proposal["status"] == "awaiting_approval":
            raise ProposalExecutionFailed
        raise ProposalDecided(proposal)

    def update_task(self, task_id, details):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = self._get_task(connection, task_id)
            same_time = self._when(current["remind_at"]) == self._when(details["remind_at"])
            # A legacy edit of task text keeps a schedule if its start time is unchanged.
            repeat = details.get("reminder_repeat", current["reminder_repeat"] if same_time else None)
            zone = details.get("reminder_timezone", current["reminder_timezone"] if same_time else None)
            changed = not same_time or (repeat, zone) != (current["reminder_repeat"], current["reminder_timezone"])
            timestamp = now()
            row = self._change_task(connection, """
                UPDATE tasks SET title=:title, notes=:notes, due_on=:due_on, remind_at=:remind_at,
                    reminder_repeat=:repeat, reminder_timezone=:zone,
                    reminder_paused=CASE WHEN :remind_at IS NULL THEN 0 ELSE reminder_paused END,
                    reminded_at=CASE WHEN :changed THEN NULL ELSE reminded_at END,
                    notification_sent_at=CASE WHEN :changed THEN NULL ELSE notification_sent_at END,
                    reminder_revision=reminder_revision+:changed, updated_at=:timestamp
                WHERE id=:id RETURNING *
            """, {**details, "id": task_id, "repeat": repeat, "zone": zone, "changed": changed}, "task.updated", timestamp)
            return self._task_view(row, datetime.fromisoformat(timestamp))

    def set_task_completed(self, task_id, completed):
        with self.connect() as connection:
            timestamp = now()
            row = self._change_task(connection,
                """UPDATE tasks SET
                       updated_at=CASE WHEN (completed_at IS NOT NULL) = :completed THEN updated_at ELSE :timestamp END,
                       completed_at=CASE WHEN :completed THEN COALESCE(completed_at, :timestamp) ELSE NULL END,
                       reminder_revision=reminder_revision+((completed_at IS NOT NULL) != :completed),
                       reminded_at=CASE WHEN NOT :completed AND completed_at IS NOT NULL AND reminder_repeat IS NULL
                                        THEN NULL ELSE reminded_at END,
                       notification_sent_at=CASE WHEN NOT :completed AND completed_at IS NOT NULL AND reminder_repeat IS NULL
                                                 THEN NULL ELSE notification_sent_at END
                   WHERE id=:id RETURNING *""",
                {"id": task_id, "completed": completed}, "task.completed" if completed else "task.reopened", timestamp,
            )
            return self._task_view(row, datetime.fromisoformat(timestamp))

    def delete_task(self, task_id):
        with self.connect() as connection:
            self._change_task(connection, "DELETE FROM tasks WHERE id=:id RETURNING id",
                              {"id": task_id}, "task.deleted", now())

    def reminder_settings(self):
        with self.connect() as connection:
            return self._read_reminder_settings(connection)

    @staticmethod
    def _read_reminder_settings(connection):
        settings = connection.execute("SELECT value FROM settings WHERE name='task_reminder_settings'").fetchone()
        if settings:
            return json.loads(settings["value"])
        enabled = connection.execute("SELECT value FROM settings WHERE name='task_reminders_enabled'").fetchone()
        return {"enabled": json.loads(enabled["value"]) if enabled else True,
                "quiet_enabled": False, "quiet_start": "22:00:00", "quiet_end": "07:00:00"}

    def save_reminder_settings(self, settings):
        self.set_setting("task_reminder_settings", settings)

    def set_reminder_action(self, task_id, action):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._get_task(connection, task_id)
            timestamp = now()
            reference = datetime.fromisoformat(timestamp)
            if row["remind_at"] is None:
                if action == "cancel":
                    return self._task_view(row, reference)
                raise ValueError("请先设置提醒时间")
            if action == "cancel":
                row = self._change_task(connection, """
                    UPDATE tasks SET remind_at=NULL, reminded_at=NULL, notification_sent_at=NULL,
                        reminder_repeat=NULL, reminder_timezone=NULL, reminder_paused=0,
                        reminder_revision=reminder_revision+1, updated_at=:timestamp WHERE id=:id RETURNING *
                """, {"id": task_id}, "task.reminder_cancelled", timestamp)
            elif bool(row["reminder_paused"]) != (action == "pause"):
                row = self._change_task(connection, """
                    UPDATE tasks SET reminder_paused=:paused, reminder_revision=reminder_revision+1,
                        updated_at=:timestamp WHERE id=:id RETURNING *
                """, {"id": task_id, "paused": action == "pause"},
                    "task.reminder_paused" if action == "pause" else "task.reminder_resumed", timestamp)
            return self._task_view(row, reference)

    @staticmethod
    def _get_task(connection, task_id):
        row = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise LookupError("待办不存在")
        return row

    @staticmethod
    def _when(value):
        return datetime.fromisoformat(value).astimezone(UTC) if value is not None else None

    def _task_reminder_window(self, row, reference):
        if row["completed_at"] or row["reminder_paused"] or not row["remind_at"]:
            return None, None
        return reminder_window(self._when(row["remind_at"]), row["reminder_repeat"], row["reminder_timezone"], reference)

    def _task_view(self, row, reference):
        _, upcoming = self._task_reminder_window(row, reference)
        return {**self._public_task(row), "next_reminder_at": upcoming.isoformat() if upcoming is not None else None}

    @staticmethod
    def _public_task(row):
        result = dict(row)
        result.pop("reminder_revision")
        result["reminder_paused"] = bool(row["reminder_paused"])
        return result

    @staticmethod
    def _occurrence_id(row, occurrence):
        return f"{row['id']}:{row['reminder_revision']}:{occurrence.isoformat()}"

    def _due_occurrences(self, connection, reference):
        rows = connection.execute("""
            SELECT * FROM tasks WHERE completed_at IS NULL AND reminder_paused=0 AND remind_at IS NOT NULL
                AND julianday(remind_at)<=julianday(?) AND (reminder_repeat IS NOT NULL OR reminded_at IS NULL)
        """, (reference.isoformat(),)).fetchall()
        due = []
        for row in rows:
            occurrence, _ = self._task_reminder_window(row, reference)
            acknowledged = self._when(row["reminded_at"])
            if occurrence is not None and (acknowledged is None or acknowledged < occurrence):
                due.append((row, occurrence))
        return sorted(due, key=lambda item: (item[1], item[0]["created_at"], item[0]["id"]))

    def _reminder_view(self, row, occurrence):
        return {**self._public_task(row), "occurrence_at": occurrence.isoformat(),
                "occurrence_id": self._occurrence_id(row, occurrence)}

    def claim_due_notifications(self):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            timestamp = now()
            reference = datetime.fromisoformat(timestamp)
            settings = self._read_reminder_settings(connection)
            if not settings["enabled"] or quiet_hours_active(settings, reference.astimezone().time()):
                return []
            claimed = []
            for row, occurrence in self._due_occurrences(connection, reference):
                sent = self._when(row["notification_sent_at"])
                if sent is not None and sent >= occurrence:
                    continue
                connection.execute("UPDATE tasks SET notification_sent_at=? WHERE id=?", (timestamp, row["id"]))
                claimed.append(self._reminder_view(row, occurrence))
            if claimed:
                connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)",
                                   ("task.reminder_notifications_queued", timestamp))
            return claimed

    def due_reminders(self):
        with self.connect() as connection:
            if not self._read_reminder_settings(connection)["enabled"]:
                return []
            rows = self._due_occurrences(connection, datetime.fromisoformat(now()))
            return [self._reminder_view(row, occurrence) for row, occurrence in rows]

    def acknowledge_reminder(self, task_id, occurrence_id=None):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            timestamp = now()
            row = self._get_task(connection, task_id)
            occurrence, _ = self._task_reminder_window(row, datetime.fromisoformat(timestamp))
            if occurrence_id is not None:
                if occurrence is None or occurrence_id != self._occurrence_id(row, occurrence):
                    raise ReminderChanged
            elif row["reminder_repeat"]:
                raise ReminderChanged
            if occurrence is None or not self._read_reminder_settings(connection)["enabled"]:
                return False
            acknowledged = self._when(row["reminded_at"])
            if acknowledged is not None and acknowledged >= occurrence:
                return False
            connection.execute("UPDATE tasks SET reminded_at=?, updated_at=? WHERE id=?", (timestamp, timestamp, task_id))
            connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)", ("task.reminder_acknowledged", timestamp))
            return True

    @staticmethod
    def _change_task(connection, command, parameters, event, timestamp):
        with closing(connection.execute(command, {**parameters, "timestamp": timestamp})) as cursor:
            task = cursor.fetchone()
        if task is None:
            raise LookupError("待办不存在")
        connection.execute("INSERT INTO audit(event, created_at) VALUES (?, ?)", (event, timestamp))
        return dict(task)
