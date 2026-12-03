"""Pydantic contracts for JSON documents stored in the database and exchanged with the UI."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Experience(BaseModel):
    company: str = ""
    title: str = ""
    location: str = ""
    start: str = ""  # YYYY-MM
    end: str = ""  # YYYY-MM or "" when current
    current: bool = False
    bullets: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class Education(BaseModel):
    institution: str = ""
    degree: str = ""
    field: str = ""
    start: str = ""
    end: str = ""
    details: str = ""


class Certification(BaseModel):
    name: str = ""
    issuer: str = ""
    date: str = ""


class Project(BaseModel):
    name: str = ""
    description: str = ""
    bullets: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    url: str = ""


class Skill(BaseModel):
    name: str
    category: str = "technical"  # technical|interpersonal|tool|language|domain
    years: float | None = None


class Contact(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin: str = ""
    website: str = ""
    github: str = ""


class ProfileData(BaseModel):
    contact: Contact = Field(default_factory=Contact)
    headline: str = ""
    summary: str = ""
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)


class Preferences(BaseModel):
    desired_titles: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    work_modes: list[str] = Field(default_factory=list)  # remote|hybrid|onsite
    employment_types: list[str] = Field(default_factory=list)  # full-time|part-time|contract|internship
    industries: list[str] = Field(default_factory=list)
    excluded_companies: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_currency: str = "USD"
    work_authorization: str = ""  # the user's own statement; never inferred
    career_goals: str = ""
    max_commute_km: float | None = None
    home_lat: float | None = None
    home_lon: float | None = None


class AgentRules(BaseModel):
    daily_application_limit: int = 5
    min_match_score: float = 70
    min_salary: float | None = None
    max_commute_km: float | None = None
    industries: list[str] = Field(default_factory=list)
    excluded_companies: list[str] = Field(default_factory=list)
    employment_types: list[str] = Field(default_factory=list)
    remote_only: bool = False
    # Conditions that always send an application to the human before submission.
    require_approval: list[str] = Field(
        default_factory=lambda: ["legal_declaration", "unknown_salary", "new_answers", "unmet_mandatory", "suspicious"]
    )
    allowed_portals: list[str] = Field(default_factory=lambda: ["mock"])  # adapters allowed to submit autonomously
    max_review_iterations: int = 3


class AgentPermissions(BaseModel):
    discover_jobs: bool = True
    generate_documents: bool = True
    fill_forms: bool = False
    submit_applications: bool = False
    read_email: bool = False
    send_email: bool = False
    create_calendar_events: bool = False
    research_companies: bool = True


class AgentSchedule(BaseModel):
    enabled: bool = False
    days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])  # Monday=0
    start_hour: int = 9
    end_hour: int = 18
    timezone: str = "UTC"
    cycle_minutes: int = 120


class RawJob(BaseModel):
    """What a source adapter returns, before normalisation."""

    source: str
    source_id: str
    url: str = ""
    apply_url: str = ""
    direct: bool = False
    company: str = ""
    title: str = ""
    location: str = ""
    work_mode: str = "unknown"
    employment_type: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = ""
    salary_period: str = ""
    description: str = ""
    posted_at: str | None = None
    closes_at: str | None = None
    industry: str = ""


class ScoreItem(BaseModel):
    score: float | None  # 0-100, None when it cannot be assessed
    basis: Literal["evidence", "estimate", "unknown"]
    explanation: str
    details: dict = Field(default_factory=dict)


class ResumeSection(BaseModel):
    company: str = ""
    title: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    bullets: list[str] = Field(default_factory=list)


class ResumeDoc(BaseModel):
    contact: Contact = Field(default_factory=Contact)
    headline: str = ""
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[ResumeSection] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
