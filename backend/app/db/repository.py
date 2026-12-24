"""Repository interface with PostgreSQL+pgvector and in-memory implementations."""

from datetime import datetime, timezone
import math
from typing import Any, Protocol
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.models.hiring import (
    AuditEntry,
    CandidateApplicationInput,
    CandidateRecord,
    CandidateStage,
    HiringRequestInput,
    InboxMessage,
    KnowledgeDoc,
    RequisitionStatus,
    UserRole,
)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.8f}" for v in vec) + "]"


class HiringRepository(Protocol):
    """Persistence contract shared by Postgres and in-memory stores."""

    def create_user(
        self, email: str, password_hash: str, full_name: str, role: UserRole | str, user_id: str | None = None
    ) -> dict[str, Any]: ...
    def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...
    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None: ...
    def create_requisition(
        self, req: HiringRequestInput, req_id: str | None = None, created_by_user_id: str | None = None
    ) -> dict[str, Any]: ...
    def get_requisition(self, req_id: str) -> dict[str, Any] | None: ...
    def list_requisitions(self, created_by_user_id: str | None = None) -> list[dict[str, Any]]: ...
    def list_open_jobs(self) -> list[dict[str, Any]]: ...
    def update_requisition(self, req_id: str, **fields: Any) -> dict[str, Any] | None: ...
    def add_jd_version(
        self, req_id: str, version: int, jd_json: dict[str, Any], approval_status: str | None = None, feedback: str = ""
    ) -> None: ...
    def add_candidate(
        self,
        req_id: str,
        payload: CandidateApplicationInput,
        redacted_resume: str,
        candidate_id: str | None = None,
        user_id: str | None = None,
    ) -> CandidateRecord: ...
    def list_candidates(self, req_id: str) -> list[CandidateRecord]: ...
    def list_candidates_for_user(self, user_id: str) -> list[CandidateRecord]: ...
    def get_candidate(self, candidate_id: str) -> CandidateRecord | None: ...
    def update_candidate(self, candidate_id: str, **fields: Any) -> CandidateRecord | None: ...
    def add_inbox_message(self, msg: InboxMessage) -> InboxMessage: ...
    def list_inbox_messages(self, req_id: str) -> list[InboxMessage]: ...
    def add_audit_log(self, req_id: str, entry: AuditEntry) -> None: ...
    def list_audit_logs(self, req_id: str) -> list[dict[str, Any]]: ...
    def upsert_knowledge_doc(self, doc: KnowledgeDoc, embedding: list[float]) -> None: ...
    def search_knowledge_docs(
        self, query_embedding: list[float], category: str | None = None, limit: int = 3
    ) -> list[dict[str, Any]]: ...


class InMemoryHiringRepository:
    """Fast in-memory repository for unit tests and zero-DB dry runs."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.requisitions: dict[str, dict[str, Any]] = {}
        self.jd_versions: list[dict[str, Any]] = []
        self.candidates: dict[str, CandidateRecord] = {}
        self.inbox: list[InboxMessage] = []
        self.audit_logs: list[dict[str, Any]] = []
        self.knowledge_docs: dict[str, tuple[KnowledgeDoc, list[float]]] = {}

    def create_user(
        self, email: str, password_hash: str, full_name: str, role: UserRole | str, user_id: str | None = None
    ) -> dict[str, Any]:
        norm_email = email.strip().lower()
        if self.get_user_by_email(norm_email):
            raise ValueError(f"Email '{norm_email}' is already registered")
        uid = user_id or f"usr_{uuid4().hex[:8]}"
        role_val = role.value if isinstance(role, UserRole) else str(role)
        rec = {
            "user_id": uid,
            "email": norm_email,
            "password_hash": password_hash,
            "full_name": full_name.strip(),
            "role": role_val,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.users[uid] = rec
        return rec

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        norm = email.strip().lower()
        for u in self.users.values():
            if u["email"] == norm:
                return u
        return None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        return self.users.get(user_id)

    def create_requisition(
        self, req: HiringRequestInput, req_id: str | None = None, created_by_user_id: str | None = None
    ) -> dict[str, Any]:
        rid = req_id or f"req_{uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        record = {
            "req_id": rid,
            "thread_id": f"thread_{rid}",
            "created_by_user_id": created_by_user_id,
            "title": req.title,
            "department": req.department,
            "seniority": req.seniority,
            "status": RequisitionStatus.INIT.value,
            "request_json": req.model_dump(),
            "current_jd_json": None,
            "posting_urls": [],
            "resume_at": None,
            "modify_count": 0,
            "jd_revision_count": 0,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        self.requisitions[rid] = record
        return record

    def get_requisition(self, req_id: str) -> dict[str, Any] | None:
        return self.requisitions.get(req_id)

    def list_requisitions(self, created_by_user_id: str | None = None) -> list[dict[str, Any]]:
        rows = list(self.requisitions.values())
        if created_by_user_id:
            rows = [r for r in rows if r.get("created_by_user_id") == created_by_user_id]
        return rows

    def list_open_jobs(self) -> list[dict[str, Any]]:
        open_statuses = {
            RequisitionStatus.POSTED.value,
            RequisitionStatus.WAITING_SOURCING.value,
            RequisitionStatus.MONITORING.value,
        }
        return [
            {
                "req_id": r["req_id"],
                "title": r["title"],
                "department": r["department"],
                "seniority": r["seniority"],
                "status": r["status"],
                "location": (r.get("request_json") or {}).get("location", ""),
                "work_mode": (r.get("request_json") or {}).get("work_mode", ""),
                "jd": r.get("current_jd_json"),
                "posting_urls": r.get("posting_urls", []),
            }
            for r in self.requisitions.values()
            if r.get("status") in open_statuses and r.get("current_jd_json")
        ]

    def update_requisition(self, req_id: str, **fields: Any) -> dict[str, Any] | None:
        rec = self.requisitions.get(req_id)
        if not rec:
            return None
        for k, v in fields.items():
            if isinstance(v, datetime):
                v = v.isoformat()
            elif isinstance(v, RequisitionStatus):
                v = v.value
            rec[k] = v
        rec["updated_at"] = datetime.now(timezone.utc).isoformat()
        return rec

    def add_jd_version(
        self, req_id: str, version: int, jd_json: dict[str, Any], approval_status: str | None = None, feedback: str = ""
    ) -> None:
        self.jd_versions.append(
            {
                "req_id": req_id,
                "version": version,
                "jd_json": jd_json,
                "approval_status": approval_status,
                "feedback": feedback,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def add_candidate(
        self,
        req_id: str,
        payload: CandidateApplicationInput,
        redacted_resume: str,
        candidate_id: str | None = None,
        user_id: str | None = None,
    ) -> CandidateRecord:
        cid = candidate_id or f"cand_{uuid4().hex[:8]}"
        rec = CandidateRecord(
            candidate_id=cid,
            req_id=req_id,
            user_id=user_id,
            name=payload.name,
            email=payload.email,
            phone=payload.phone,
            resume_text=payload.resume_text,
            redacted_resume=redacted_resume,
            years_experience=payload.years_experience,
            stage=CandidateStage.APPLIED,
        )
        self.candidates[cid] = rec
        return rec

    def list_candidates(self, req_id: str) -> list[CandidateRecord]:
        return [c for c in self.candidates.values() if c.req_id == req_id]

    def list_candidates_for_user(self, user_id: str) -> list[CandidateRecord]:
        return [c for c in self.candidates.values() if c.user_id == user_id]

    def get_candidate(self, candidate_id: str) -> CandidateRecord | None:
        return self.candidates.get(candidate_id)

    def update_candidate(self, candidate_id: str, **fields: Any) -> CandidateRecord | None:
        rec = self.candidates.get(candidate_id)
        if not rec:
            return None
        normalized = dict(fields)
        if "stage" in normalized and isinstance(normalized["stage"], str):
            normalized["stage"] = CandidateStage(normalized["stage"])
        updated = rec.model_copy(update=normalized)
        self.candidates[candidate_id] = updated
        return updated

    def add_inbox_message(self, msg: InboxMessage) -> InboxMessage:
        self.inbox.append(msg)
        return msg

    def list_inbox_messages(self, req_id: str) -> list[InboxMessage]:
        return [m for m in self.inbox if m.req_id == req_id]

    def add_audit_log(self, req_id: str, entry: AuditEntry) -> None:
        self.audit_logs.append(
            {
                "req_id": req_id,
                "node": entry.node,
                "actor": entry.actor,
                "action": entry.action,
                "details": entry.details,
                "created_at": entry.timestamp.isoformat(),
            }
        )

    def list_audit_logs(self, req_id: str) -> list[dict[str, Any]]:
        return [log for log in self.audit_logs if log["req_id"] == req_id]

    def upsert_knowledge_doc(self, doc: KnowledgeDoc, embedding: list[float]) -> None:
        self.knowledge_docs[doc.doc_id] = (doc, embedding)

    def search_knowledge_docs(
        self, query_embedding: list[float], category: str | None = None, limit: int = 3
    ) -> list[dict[str, Any]]:
        scored: list[dict[str, Any]] = []
        for doc, vec in self.knowledge_docs.values():
            if category and doc.category != category:
                continue
            scored.append(
                {
                    "doc_id": doc.doc_id,
                    "category": doc.category,
                    "title": doc.title,
                    "content": doc.content,
                    "metadata": doc.metadata,
                    "similarity": round(_cosine_similarity(query_embedding, vec), 4),
                }
            )
        scored.sort(key=lambda item: item["similarity"], reverse=True)
        return scored[:limit]


class PostgresHiringRepository:
    """PostgreSQL + pgvector implementation for single-DB persistence."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self.database_url, row_factory=dict_row, autocommit=True)

    def create_user(
        self, email: str, password_hash: str, full_name: str, role: UserRole | str, user_id: str | None = None
    ) -> dict[str, Any]:
        norm_email = email.strip().lower()
        if self.get_user_by_email(norm_email):
            raise ValueError(f"Email '{norm_email}' is already registered")
        uid = user_id or f"usr_{uuid4().hex[:8]}"
        role_val = role.value if isinstance(role, UserRole) else str(role)
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO users (user_id, email, password_hash, full_name, role)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING *
                """,
                (uid, norm_email, password_hash, full_name.strip(), role_val),
            ).fetchone()
            assert row is not None
            return dict(row)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = %s", (email.strip().lower(),)
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = %s", (user_id,)).fetchone()
            return dict(row) if row else None

    def create_requisition(
        self, req: HiringRequestInput, req_id: str | None = None, created_by_user_id: str | None = None
    ) -> dict[str, Any]:
        rid = req_id or f"req_{uuid4().hex[:8]}"
        thread_id = f"thread_{rid}"
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO requisitions (
                    req_id, thread_id, created_by_user_id, title, department, seniority, status, request_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    rid,
                    thread_id,
                    created_by_user_id,
                    req.title,
                    req.department,
                    req.seniority,
                    RequisitionStatus.INIT.value,
                    Jsonb(req.model_dump()),
                ),
            ).fetchone()
            assert row is not None
            return dict(row)

    def get_requisition(self, req_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM requisitions WHERE req_id = %s", (req_id,)).fetchone()
            return dict(row) if row else None

    def list_requisitions(self, created_by_user_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if created_by_user_id:
                rows = conn.execute(
                    "SELECT * FROM requisitions WHERE created_by_user_id = %s ORDER BY created_at DESC",
                    (created_by_user_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM requisitions ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def list_open_jobs(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT req_id, title, department, seniority, status, request_json, current_jd_json, posting_urls
                FROM requisitions
                WHERE status IN ('POSTED', 'WAITING_SOURCING', 'MONITORING')
                  AND current_jd_json IS NOT NULL
                ORDER BY updated_at DESC
                """
            ).fetchall()
            return [
                {
                    "req_id": r["req_id"],
                    "title": r["title"],
                    "department": r["department"],
                    "seniority": r["seniority"],
                    "status": r["status"],
                    "location": (r.get("request_json") or {}).get("location", ""),
                    "work_mode": (r.get("request_json") or {}).get("work_mode", ""),
                    "jd": r["current_jd_json"],
                    "posting_urls": r.get("posting_urls") or [],
                }
                for r in rows
            ]

    def update_requisition(self, req_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_requisition(req_id)

        allowed = {
            "status",
            "current_jd_json",
            "posting_urls",
            "resume_at",
            "modify_count",
            "jd_revision_count",
        }
        assignments: list[str] = ["updated_at = NOW()"]
        values: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(f"Unsupported requisition update field: {k}")
            if isinstance(v, RequisitionStatus):
                v = v.value
            if k in {"current_jd_json", "posting_urls"} and v is not None:
                v = Jsonb(v)
            assignments.append(f"{k} = %s")
            values.append(v)

        values.append(req_id)
        sql = f"UPDATE requisitions SET {', '.join(assignments)} WHERE req_id = %s RETURNING *"
        with self._connect() as conn:
            row = conn.execute(sql, tuple(values)).fetchone()
            return dict(row) if row else None

    def add_jd_version(
        self, req_id: str, version: int, jd_json: dict[str, Any], approval_status: str | None = None, feedback: str = ""
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jd_versions (req_id, version, jd_json, approval_status, feedback)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (req_id, version, Jsonb(jd_json), approval_status, feedback),
            )

    def add_candidate(
        self,
        req_id: str,
        payload: CandidateApplicationInput,
        redacted_resume: str,
        candidate_id: str | None = None,
        user_id: str | None = None,
    ) -> CandidateRecord:
        cid = candidate_id or f"cand_{uuid4().hex[:8]}"
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO candidates (
                    candidate_id, req_id, user_id, name, email, phone, resume_text,
                    redacted_resume, years_experience, stage
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    cid,
                    req_id,
                    user_id,
                    payload.name,
                    payload.email,
                    payload.phone,
                    payload.resume_text,
                    redacted_resume,
                    payload.years_experience,
                    CandidateStage.APPLIED.value,
                ),
            ).fetchone()
            assert row is not None
            return CandidateRecord(**row)

    def list_candidates(self, req_id: str) -> list[CandidateRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM candidates WHERE req_id = %s ORDER BY created_at ASC", (req_id,)
            ).fetchall()
            return [CandidateRecord(**r) for r in rows]

    def list_candidates_for_user(self, user_id: str) -> list[CandidateRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM candidates WHERE user_id = %s ORDER BY created_at DESC", (user_id,)
            ).fetchall()
            return [CandidateRecord(**r) for r in rows]

    def get_candidate(self, candidate_id: str) -> CandidateRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM candidates WHERE candidate_id = %s", (candidate_id,)
            ).fetchone()
            return CandidateRecord(**row) if row else None

    def update_candidate(self, candidate_id: str, **fields: Any) -> CandidateRecord | None:
        if not fields:
            return self.get_candidate(candidate_id)

        allowed = {
            "rubric_score",
            "screening_reasoning",
            "stage",
            "interview_slot",
            "interview_feedback",
            "interview_decision",
            "offer_salary",
            "offer_round",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(f"Unsupported candidate update field: {k}")
            if isinstance(v, CandidateStage):
                v = v.value
            assignments.append(f"{k} = %s")
            values.append(v)

        values.append(candidate_id)
        sql = f"UPDATE candidates SET {', '.join(assignments)} WHERE candidate_id = %s RETURNING *"
        with self._connect() as conn:
            row = conn.execute(sql, tuple(values)).fetchone()
            return CandidateRecord(**row) if row else None

    def add_inbox_message(self, msg: InboxMessage) -> InboxMessage:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO inbox_messages (message_id, req_id, candidate_id, channel, recipient, subject, body)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (msg.message_id, msg.req_id, msg.candidate_id, msg.channel, msg.recipient, msg.subject, msg.body),
            )
        return msg

    def list_inbox_messages(self, req_id: str) -> list[InboxMessage]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM inbox_messages WHERE req_id = %s ORDER BY created_at DESC", (req_id,)
            ).fetchall()
            return [InboxMessage(**r) for r in rows]

    def add_audit_log(self, req_id: str, entry: AuditEntry) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (req_id, node, actor, action, details)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (req_id, entry.node, entry.actor, entry.action, Jsonb(entry.details)),
            )

    def list_audit_logs(self, req_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE req_id = %s ORDER BY id ASC", (req_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_knowledge_doc(self, doc: KnowledgeDoc, embedding: list[float]) -> None:
        vec_str = _vector_literal(embedding)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_docs (doc_id, category, title, content, metadata, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (doc_id) DO UPDATE SET
                    category = EXCLUDED.category,
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    metadata = EXCLUDED.metadata,
                    embedding = EXCLUDED.embedding
                """,
                (doc.doc_id, doc.category, doc.title, doc.content, Jsonb(doc.metadata), vec_str),
            )

    def search_knowledge_docs(
        self, query_embedding: list[float], category: str | None = None, limit: int = 3
    ) -> list[dict[str, Any]]:
        vec_str = _vector_literal(query_embedding)
        where = "WHERE category = %s" if category else ""
        params: list[Any] = [vec_str]
        if category:
            params.append(category)
        params.extend([vec_str, limit])

        sql = f"""
            SELECT doc_id, category, title, content, metadata,
                   ROUND((1 - (embedding <=> %s::vector))::numeric, 4) AS similarity
            FROM knowledge_docs
            {where}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [dict(r) for r in rows]
