"""
models.py
=========
Atlas Assurance Relational Data Models with Production PostgreSQL Indexing and Constraints.
Entities:
- User (Roles: AUTHORITY, CONTRACTOR, INSPECTOR)
- Contractor (Track record, NCRI, GSTIN)
- Project (Infrastructure entity, location coordinates, boundary bbox)
- DPRDocument (Uploaded files, hash, pre-flight validation status)
- ProjectBaseline (Authoritative baseline versioning, extracted BOQ & milestones)
- Milestone (Physical weightage, financial value, status)
- ComplianceFinding (Specific regulatory compliance findings with provenance)
- AuditLog (Tamper-evident server-generated audit trail)
"""

import datetime
import uuid
from sqlalchemy import (
    Column,
    String,
    Float,
    Integer,
    Boolean,
    DateTime,
    Date,
    ForeignKey,
    Text,
    JSON,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from database import Base

class UserRole(str):
    AUTHORITY = "AUTHORITY"
    CONTRACTOR = "CONTRACTOR"
    INSPECTOR = "INSPECTOR"

class DPRValidationStatus(str):
    UPLOADED = "UPLOADED"
    VALID = "VALID"
    INVALID = "INVALID"
    PARSED = "PARSED"
    BASELINE_READY = "BASELINE_READY"
    REJECTED = "REJECTED"

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default=UserRole.INSPECTOR)
    organization = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    # Relationships
    dpr_uploads = relationship("DPRDocument", back_populates="uploader")
    baselines_approved = relationship("ProjectBaseline", back_populates="approver")
    audit_logs = relationship("AuditLog", back_populates="actor")

class Contractor(Base):
    __tablename__ = "contractors"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_name = Column(String(255), nullable=False, unique=True, index=True)
    gstin = Column(String(15), nullable=True, unique=True, index=True)
    pan = Column(String(10), nullable=True, index=True)
    ncri_score = Column(Integer, default=100, nullable=False)
    status = Column(String(50), default="ACTIVE", nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    projects = relationship("Project", back_populates="contractor")

class Project(Base):
    __tablename__ = "projects"

    id = Column(String(50), primary_key=True)  # e.g., 'PRJ-NMA'
    name = Column(String(255), nullable=False, index=True)
    client_authority = Column(String(255), nullable=False)
    contractor_id = Column(String(36), ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    project_type = Column(String(50), default="road", nullable=False)  # road, building, bridge, drainage, etc.
    location_name = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    bbox = Column(JSON, nullable=True)  # [min_lon, min_lat, max_lon, max_lat]
    sanctioned_budget_cr = Column(Float, nullable=True)
    planned_start_date = Column(Date, nullable=True)
    planned_end_date = Column(Date, nullable=True)
    created_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    # Relationships
    contractor = relationship("Contractor", back_populates="projects")
    dprs = relationship("DPRDocument", back_populates="project", cascade="all, delete-orphan")
    baselines = relationship("ProjectBaseline", back_populates="project", cascade="all, delete-orphan")
    milestones = relationship("Milestone", back_populates="project", cascade="all, delete-orphan")
    compliance_findings = relationship("ComplianceFinding", back_populates="project", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_projects_type", "project_type"),
        Index("idx_projects_created_at", "created_at"),
    )

class DPRDocument(Base):
    __tablename__ = "dpr_documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(50), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(512), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    document_type = Column(String(50), default="ORIGINAL_DPR", nullable=False)
    validation_status = Column(String(50), default=DPRValidationStatus.UPLOADED, nullable=False)
    validation_errors = Column(JSON, default=list, nullable=False)
    validation_details = Column(JSON, default=dict, nullable=False)
    page_count = Column(Integer, default=0, nullable=False)
    uploaded_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    # Relationships
    project = relationship("Project", back_populates="dprs")
    uploader = relationship("User", back_populates="dpr_uploads")
    baselines = relationship("ProjectBaseline", back_populates="dpr_document", cascade="all, delete-orphan")
    compliance_findings = relationship("ComplianceFinding", back_populates="dpr_document", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_dpr_project_status", "project_id", "validation_status"),
        Index("idx_dpr_sha256", "sha256_hash"),
    )

class ProjectBaseline(Base):
    __tablename__ = "project_baselines"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(50), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    dpr_document_id = Column(String(36), ForeignKey("dpr_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, default=1, nullable=False)
    is_approved = Column(Boolean, default=False, nullable=False)
    approved_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    approval_notes = Column(Text, nullable=True)

    # Core Extracted Baseline Data
    project_name = Column(String(255), nullable=True)
    authority = Column(String(255), nullable=True)
    contractor_name = Column(String(255), nullable=True)
    sanctioned_budget_cr = Column(Float, nullable=True)
    duration_months = Column(Float, nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    scope_summary = Column(Text, nullable=True)
    
    # Structured JSON payloads
    technical_specifications = Column(JSON, default=dict, nullable=False)
    boq_items = Column(JSON, default=list, nullable=False)
    boq_completeness = Column(String(50), nullable=True)     # COMPLETE/PARTIAL/NO_BOQ/UNREADABLE_BOQ
    extracted_facts = Column(JSON, default=dict, nullable=False)
    provenance = Column(JSON, default=dict, nullable=False)
    deterministic_checks = Column(JSON, default=dict, nullable=False)
    compliance_accounting = Column(JSON, default=dict, nullable=False)  # rule evaluation stats
    document_classification = Column(JSON, default=dict, nullable=False)  # DPR classifier output

    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    # Relationships
    project = relationship("Project", back_populates="baselines")
    dpr_document = relationship("DPRDocument", back_populates="baselines")
    approver = relationship("User", back_populates="baselines_approved")
    milestones = relationship("Milestone", back_populates="baseline", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_project_baseline_version"),
        Index("idx_baseline_project_approved", "project_id", "is_approved"),
    )

class Milestone(Base):
    __tablename__ = "milestones"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(50), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    baseline_id = Column(String(36), ForeignKey("project_baselines.id", ondelete="CASCADE"), nullable=False, index=True)
    sequence_order = Column(Integer, nullable=False, default=1)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    target_date = Column(Date, nullable=True)
    physical_weightage_pct = Column(Float, nullable=True)   # null if not reliably extracted
    financial_value_cr = Column(Float, nullable=True)        # null if not reliably extracted
    source_page = Column(Integer, nullable=True)             # page provenance from DPR
    evidence_snippet = Column(Text, nullable=True)           # extraction evidence
    status = Column(String(50), default="PENDING", nullable=False)

    project = relationship("Project", back_populates="milestones")
    baseline = relationship("ProjectBaseline", back_populates="milestones")

    __table_args__ = (
        Index("idx_milestone_baseline_seq", "baseline_id", "sequence_order"),
    )

class ComplianceFinding(Base):
    __tablename__ = "compliance_findings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(50), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    dpr_document_id = Column(String(36), ForeignKey("dpr_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(String(100), nullable=False, index=True)
    category = Column(String(100), nullable=False)
    severity = Column(String(50), default="mandatory", nullable=False)  # mandatory, advisory, critical
    status = Column(String(50), nullable=False)  # PASS, FAIL, WARNING, NOT_CHECKED, PRESENT, MISSING, EXPIRED
    reason = Column(Text, nullable=True)
    evidence_text = Column(Text, nullable=True)
    page_number = Column(Integer, nullable=True)
    confidence = Column(Float, default=1.0, nullable=False)
    source_document = Column(String(255), nullable=True)
    clause_ref = Column(String(255), nullable=True)
    remedy_hint = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="compliance_findings")
    dpr_document = relationship("DPRDocument", back_populates="compliance_findings")

    __table_args__ = (
        Index("idx_compliance_dpr_rule", "dpr_document_id", "rule_id"),
        Index("idx_compliance_status", "status"),
    )

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_email = Column(String(255), nullable=True)
    actor_role = Column(String(50), nullable=True)
    action = Column(String(100), nullable=False, index=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, nullable=False, index=True)
    object_type = Column(String(100), nullable=False, index=True)
    object_id = Column(String(100), nullable=False, index=True)
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=True)
    metadata_json = Column(JSON, nullable=True)
    ip_address = Column(String(50), nullable=True)

    actor = relationship("User", back_populates="audit_logs")
