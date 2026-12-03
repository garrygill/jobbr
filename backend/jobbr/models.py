"""Database schema. See docs/database.md for the narrative version."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, EmbeddingType


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _id():
    return mapped_column(String(32), primary_key=True, default=uid)


def _user():
    return mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    onboarded: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # theme, retention_days, …
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Profile(Base):
    """Master professional profile: the single source of truth for every generated document."""

    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.ProfileData
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.Preferences
    embedding: Mapped[list | None] = mapped_column(EmbeddingType, nullable=True)
    source_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class SourceConfig(Base):
    """A job source the user enabled: a public feed, or one employer's ATS board."""

    __tablename__ = "source_configs"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    kind: Mapped[str] = mapped_column(String(40))  # greenhouse, lever, remotive, usajobs, …
    label: Mapped[str] = mapped_column(String(200), default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # {"token": "acme"} etc.
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(500), default="")
    last_count: Mapped[int] = mapped_column(Integer, default=0)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "source_id", name="uq_job_source"),
        Index("ix_job_fingerprint", "user_id", "fingerprint"),
    )
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    source: Mapped[str] = mapped_column(String(40))
    source_id: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(2000), default="")
    apply_url: Mapped[str] = mapped_column(String(2000), default="")
    direct: Mapped[bool] = mapped_column(Boolean, default=False)  # employer's own ATS/careers page
    company: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    location: Mapped[str] = mapped_column(String(500), default="")
    work_mode: Mapped[str] = mapped_column(String(20), default="unknown")  # remote|hybrid|onsite|unknown
    employment_type: Mapped[str] = mapped_column(String(40), default="")
    industry: Mapped[str] = mapped_column(String(100), default="")
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str] = mapped_column(String(8), default="")
    salary_period: Mapped[str] = mapped_column(String(10), default="")  # year|hour|month
    description: Mapped[str] = mapped_column(Text, default="")  # sanitised plain text (untrusted data)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closes_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    canonical_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # set when this row is a duplicate
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)  # active|expired|duplicate|suspicious
    flags: Mapped[dict] = mapped_column(JSON, default=dict)  # fraud signals, injection flags, alt sources
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)  # extracted requirements
    match: Mapped[dict] = mapped_column(JSON, default=dict)  # compatibility report
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    embedding: Mapped[list | None] = mapped_column(EmbeddingType, nullable=True)
    saved: Mapped[bool] = mapped_column(Boolean, default=False)
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False)


class Resume(Base):
    __tablename__ = "resumes"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    kind: Mapped[str] = mapped_column(String(20), default="tailored")  # master|tailored
    job_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.ResumeDoc
    text: Mapped[str] = mapped_column(Text, default="")
    changes: Mapped[list] = mapped_column(JSON, default=list)  # human-readable change log
    review: Mapped[dict] = mapped_column(JSON, default=dict)  # simulated ATS / reviewer results
    files: Mapped[dict] = mapped_column(JSON, default=dict)  # {"pdf": path, "docx": path}
    submitted: Mapped[bool] = mapped_column(Boolean, default=False)  # immutable once submitted
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CoverLetter(Base):
    __tablename__ = "cover_letters"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    job_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    generated_by: Mapped[str] = mapped_column(String(40), default="")
    submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_application_job"),)  # no duplicate applications
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("jobs.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(30), default="discovered", index=True)
    mode: Mapped[str] = mapped_column(String(20), default="manual")
    resume_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cover_letter_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    answers: Mapped[list] = mapped_column(JSON, default=list)  # [{question, answer, source, sensitive}]
    decisions: Mapped[dict] = mapped_column(JSON, default=dict)  # human decisions the agent may reuse on resume
    confirmation: Mapped[dict] = mapped_column(JSON, default=dict)  # {text, url, screenshot, at}
    interview: Mapped[dict] = mapped_column(JSON, default=dict)  # {at, location, interviewer, notes}
    notes: Mapped[str] = mapped_column(Text, default="")
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ApplicationEvent(Base):
    __tablename__ = "application_events"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    application_id: Mapped[str] = mapped_column(String(32), ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    type: Mapped[str] = mapped_column(String(40))  # stage_change|note|email|document|agent|reminder
    actor: Mapped[str] = mapped_column(String(20), default="user")  # user|agent|email|system
    from_stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Answer(Base):
    """User-approved screening answer library."""

    __tablename__ = "answers"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    question: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(String(80), default="", index=True)  # canonical key, e.g. work_authorization
    answer: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), default="general")
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(20), default="user")  # user|ai_draft
    embedding: Mapped[list | None] = mapped_column(EmbeddingType, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class AgentSettings(Base):
    __tablename__ = "agent_settings"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(20), default="manual")  # manual|assisted|autonomous
    paused: Mapped[bool] = mapped_column(Boolean, default=True)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, default=False)
    rules: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.AgentRules
    permissions: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.AgentPermissions
    schedule: Mapped[dict] = mapped_column(JSON, default=dict)  # schemas.AgentSchedule
    autonomous_authorized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_cycle_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    kind: Mapped[str] = mapped_column(String(30))  # cycle|discovery|application|email_sync|…
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # queued|running|waiting_human|completed|failed|stopped
    title: Mapped[str] = mapped_column(String(300), default="")
    current_step: Mapped[str] = mapped_column(String(300), default="")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    site: Mapped[str] = mapped_column(String(500), default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentStep(Base):
    __tablename__ = "agent_steps"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="action")  # action|explanation|decision|document|error
    title: Mapped[str] = mapped_column(String(500), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    screenshot: Mapped[str | None] = mapped_column(String(500), nullable=True)


class Intervention(Base):
    """Something only the human may decide or do."""

    __tablename__ = "interventions"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    # approval|captcha|mfa|identity_verification|legal_declaration|sensitive_question|unknown_answer|account_required
    title: Mapped[str] = mapped_column(String(500), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|resolved|dismissed
    resolution: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    actor: Mapped[str] = mapped_column(String(20), default="user")
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str] = mapped_column(String(40), default="")
    target_id: Mapped[str] = mapped_column(String(64), default="")
    summary: Mapped[str] = mapped_column(String(500), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)  # redacted before storage


class Integration(Base):
    __tablename__ = "integrations"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    provider: Mapped[str] = mapped_column(String(30))  # imap|gmail|outlook
    account: Mapped[str] = mapped_column(String(320), default="")
    credentials_enc: Mapped[str] = mapped_column(Text, default="")  # Fernet-encrypted JSON
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(200), default="connected")
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Email(Base):
    __tablename__ = "emails"
    __table_args__ = (UniqueConstraint("user_id", "message_id", name="uq_email_msg"),)
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    integration_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message_id: Mapped[str] = mapped_column(String(500))
    thread_id: Mapped[str] = mapped_column(String(500), default="")
    from_addr: Mapped[str] = mapped_column(String(500), default="")
    to_addr: Mapped[str] = mapped_column(String(500), default="")
    subject: Mapped[str] = mapped_column(String(1000), default="")
    body: Mapped[str] = mapped_column(Text, default="")  # sanitised plain text (untrusted data)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    category: Mapped[str] = mapped_column(String(40), default="other", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)  # evidence, interview time, links
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class EmailDraft(Base):
    __tablename__ = "email_drafts"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # reply target
    kind: Mapped[str] = mapped_column(String(30), default="follow_up")
    to_addr: Mapped[str] = mapped_column(String(500), default="")
    subject: Mapped[str] = mapped_column(String(1000), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|sent|discarded
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    location: Mapped[str] = mapped_column(String(1000), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed|created|cancelled
    provider: Mapped[str] = mapped_column(String(30), default="")
    external_id: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class InterviewPrep(Base):
    __tablename__ = "interview_preps"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    application_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MockInterview(Base):
    __tablename__ = "mock_interviews"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _user()
    prep_id: Mapped[str] = mapped_column(String(32), ForeignKey("interview_preps.id", ondelete="CASCADE"))
    turns: Mapped[list] = mapped_column(JSON, default=list)  # [{question, kind, answer, feedback}]
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AISettings(Base):
    __tablename__ = "ai_settings"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    models: Mapped[dict] = mapped_column(JSON, default=dict)  # {"reason": "qwen3:8b", "embed": "bge-m3", "vision": ""}
    options: Mapped[dict] = mapped_column(JSON, default=dict)  # temperature, num_ctx, …


class Task(Base):
    """Durable background task record (the queue itself is Redis or in-process)."""

    __tablename__ = "tasks"
    id: Mapped[str] = _id()
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
