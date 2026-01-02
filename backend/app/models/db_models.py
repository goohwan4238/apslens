"""SQLAlchemy ORM models for database tables."""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


class TargetDatabaseModel(Base):
    """ORM model for target_databases table.

    Stores configuration for multiple target databases that can be queried.
    Each target has its own schema descriptions, FK relationships, and keyword mappings.
    """

    __tablename__ = "target_databases"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    name = Column(String(100), unique=True, nullable=False, index=True)  # Identifier (e.g., vmsworks_prod)
    display_name = Column(String(200), nullable=False)  # Display name (e.g., VMS Works 운영)
    description = Column(Text, nullable=True)
    connection_url = Column(String(500), nullable=False)  # Async connection string
    sync_connection_url = Column(String(500), nullable=True)  # Sync connection for migrations
    db_type = Column(String(50), default="postgresql")
    schema_name = Column(String(100), default="public")
    is_active = Column(Boolean, default=True, index=True)
    is_default = Column(Boolean, default=False, index=True)  # Only one can be default
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    schema_descriptions = relationship("SchemaDescriptionModel", back_populates="target", cascade="all, delete-orphan")
    fk_relationships = relationship("FKRelationshipModel", back_populates="target", cascade="all, delete-orphan")
    keyword_mappings = relationship("KeywordMappingModel", back_populates="target", cascade="all, delete-orphan")
    prompts = relationship("PromptModel", back_populates="target", cascade="all, delete-orphan")
    query_history = relationship("QueryHistoryModel", back_populates="target")
    domain_glossary = relationship("DomainGlossaryModel", back_populates="target", cascade="all, delete-orphan")
    column_value_codes = relationship("ColumnValueCodeModel", back_populates="target", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "connection_url": self.connection_url,
            "sync_connection_url": self.sync_connection_url,
            "db_type": self.db_type,
            "schema_name": self.schema_name,
            "is_active": self.is_active,
            "is_default": self.is_default,
            "metadata": self.metadata_ or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PromptModel(Base):
    """ORM model for prompts table.

    Supports target-specific prompts with fallback to global prompts.
    - target_id = NULL: Global prompt (default for all targets)
    - target_id = <uuid>: Target-specific prompt (overrides global)
    """

    __tablename__ = "prompts"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    key = Column(String(50), nullable=False, index=True)  # Not unique globally, unique per target
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    content = Column(Text, nullable=False)
    temperature = Column(Float, default=0.0)
    is_active = Column(Boolean, default=True, index=True)
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Unique constraint: key + target_id combination (allows same key for different targets)
    __table_args__ = (
        UniqueConstraint('key', 'target_id', name='uq_prompts_key_target'),
    )

    # Relationships
    target = relationship("TargetDatabaseModel", back_populates="prompts")
    history = relationship("PromptHistoryModel", back_populates="prompt", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "content": self.content,
            "temperature": self.temperature,
            "is_active": self.is_active,
            "metadata": self.metadata_ or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PromptHistoryModel(Base):
    """ORM model for prompt_history table."""

    __tablename__ = "prompt_history"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    prompt_id = Column(PGUUID(as_uuid=True), ForeignKey("prompts.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    temperature = Column(Float, nullable=False)
    metadata_ = Column("metadata", JSONB, default=dict)
    change_reason = Column(String(255), nullable=True)
    changed_by = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationship to prompt
    prompt = relationship("PromptModel", back_populates="history")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "prompt_id": str(self.prompt_id),
            "version": self.version,
            "content": self.content,
            "temperature": self.temperature,
            "metadata": self.metadata_ or {},
            "change_reason": self.change_reason,
            "changed_by": self.changed_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class QueryHistoryModel(Base):
    """ORM model for query_history table."""

    __tablename__ = "query_history"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="SET NULL"), nullable=True, index=True)
    session_id = Column(String(100), nullable=True, index=True)
    user_query = Column(Text, nullable=False)
    generated_sql = Column(Text, nullable=False)
    execution_success = Column(Boolean, default=False)
    result_count = Column(Integer, default=0)
    execution_time_ms = Column(Integer, default=0)
    llm_score = Column(Float, default=0.0)
    is_golden = Column(Boolean, default=False, index=True)
    error_message = Column(Text, nullable=True)
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # Relationships
    target = relationship("TargetDatabaseModel", back_populates="query_history")
    feedback = relationship("UserFeedbackModel", back_populates="query_history", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "session_id": self.session_id,
            "user_query": self.user_query,
            "generated_sql": self.generated_sql,
            "execution_success": self.execution_success,
            "result_count": self.result_count,
            "execution_time_ms": self.execution_time_ms,
            "llm_score": self.llm_score,
            "is_golden": self.is_golden,
            "error_message": self.error_message,
            "metadata": self.metadata_ or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class UserFeedbackModel(Base):
    """ORM model for user_feedback table."""

    __tablename__ = "user_feedback"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    query_history_id = Column(PGUUID(as_uuid=True), ForeignKey("query_history.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=True)
    is_correct = Column(Boolean, default=True)
    feedback_type = Column(String(50), nullable=True)
    comment = Column(Text, nullable=True)
    corrected_sql = Column(Text, nullable=True)
    correction_reason = Column(Text, nullable=True)
    detailed_scores = Column(JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationship to query history
    query_history = relationship("QueryHistoryModel", back_populates="feedback")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "query_history_id": str(self.query_history_id),
            "rating": self.rating,
            "is_correct": self.is_correct,
            "feedback_type": self.feedback_type,
            "comment": self.comment,
            "corrected_sql": self.corrected_sql,
            "correction_reason": self.correction_reason,
            "detailed_scores": self.detailed_scores or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class KeywordMappingModel(Base):
    """ORM model for keyword_mappings table.

    Stores keyword-to-table mappings for hybrid search.
    Each mapping has a canonical keyword with synonyms pointing to specific tables.
    """

    __tablename__ = "keyword_mappings"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    canonical_keyword = Column(String(100), nullable=False, index=True)  # Unique per target, not globally
    synonyms = Column(JSONB, default=list)  # List of synonym strings
    mapped_tables = Column(JSONB, default=list)  # List of table names
    priority = Column(Integer, default=10)  # Higher priority = more weight in search
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, index=True)
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    target = relationship("TargetDatabaseModel", back_populates="keyword_mappings")
    history = relationship("KeywordMappingHistoryModel", back_populates="keyword_mapping", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "canonical_keyword": self.canonical_keyword,
            "synonyms": self.synonyms or [],
            "mapped_tables": self.mapped_tables or [],
            "priority": self.priority,
            "description": self.description,
            "is_active": self.is_active,
            "metadata": self.metadata_ or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class KeywordMappingHistoryModel(Base):
    """ORM model for keyword_mapping_history table.

    Stores version history for keyword mappings to support rollback.
    """

    __tablename__ = "keyword_mapping_history"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    keyword_mapping_id = Column(PGUUID(as_uuid=True), ForeignKey("keyword_mappings.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    synonyms = Column(JSONB, default=list)
    mapped_tables = Column(JSONB, default=list)
    priority = Column(Integer, nullable=False)
    change_reason = Column(String(255), nullable=True)
    changed_by = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationship to keyword mapping
    keyword_mapping = relationship("KeywordMappingModel", back_populates="history")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "keyword_mapping_id": str(self.keyword_mapping_id),
            "version": self.version,
            "synonyms": self.synonyms or [],
            "mapped_tables": self.mapped_tables or [],
            "priority": self.priority,
            "change_reason": self.change_reason,
            "changed_by": self.changed_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SchemaDescriptionModel(Base):
    """ORM model for schema_descriptions table.

    Stores user-defined descriptions and keywords for database tables and columns.
    Used to enhance vector search with custom semantic information.
    """

    __tablename__ = "schema_descriptions"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    table_name = Column(String(100), nullable=False, index=True)
    column_name = Column(String(100), nullable=True)  # NULL for table-level description
    description = Column(Text, nullable=False)
    keywords = Column(JSONB, default=list)  # List of search keywords
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationship
    target = relationship("TargetDatabaseModel", back_populates="schema_descriptions")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "table_name": self.table_name,
            "column_name": self.column_name,
            "description": self.description,
            "keywords": self.keywords or [],
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class FKRelationshipModel(Base):
    """ORM model for fk_relationships table.

    Stores foreign key relationships between tables, supporting both
    DDL-defined and inferred FK relationships.
    """

    __tablename__ = "fk_relationships"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    source_table = Column(String(100), nullable=False, index=True)
    source_column = Column(String(100), nullable=False)
    target_table = Column(String(100), nullable=False, index=True)
    target_column = Column(String(100), nullable=False, default="id")
    display_column = Column(String(100), nullable=True)  # Column to display in JOIN (e.g., name, code_name)
    inference_method = Column(String(50), nullable=False, default="manual")  # 'ddl', 'naming', 'data', 'manual'
    confidence = Column(Float, default=1.0)  # Inference confidence (0.0-1.0)
    is_verified = Column(Boolean, default=False, index=True)  # Admin verification status
    is_active = Column(Boolean, default=True, index=True)
    metadata_ = Column("metadata", JSONB, default=dict)  # Additional info (category for codes, etc.)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationship
    target = relationship("TargetDatabaseModel", back_populates="fk_relationships")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "source_table": self.source_table,
            "source_column": self.source_column,
            "target_table": self.target_table,
            "target_column": self.target_column,
            "display_column": self.display_column,
            "inference_method": self.inference_method,
            "confidence": self.confidence,
            "is_verified": self.is_verified,
            "is_active": self.is_active,
            "metadata": self.metadata_ or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    @property
    def is_codes_reference(self) -> bool:
        """Check if this FK references the codes table."""
        return self.target_table == "codes"


class DomainGlossaryModel(Base):
    """ORM model for domain_glossary table.

    Stores domain-specific terminology, definitions, formulas, and business rules.
    Used to inject domain knowledge into SQL generation prompts via RAG search.

    Example:
        term: "RTF"
        full_name: "Return To Forecast"
        definition: "주문이 납기 내 생산완료될 비율"
        formula: "SUM(생산가능수량) / SUM(주문수량) * 100"
    """

    __tablename__ = "domain_glossary"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    term = Column(String(100), nullable=False, index=True)  # Unique term per target
    full_name = Column(String(255), nullable=True)  # Full name (e.g., Return To Forecast)
    definition = Column(Text, nullable=False)  # Description/definition
    category = Column(String(50), nullable=True, index=True)  # Category: metric, concept, abbreviation
    formula = Column(Text, nullable=True)  # Formula if applicable
    usage_guide = Column(Text, nullable=True)  # Usage guidelines (e.g., "rpt_ 테이블은 JOIN 불필요")
    related_tables = Column(JSONB, default=list)  # Related table names
    related_columns = Column(JSONB, default=list)  # Related column names
    examples = Column(JSONB, default=list)  # Usage examples
    keywords = Column(JSONB, default=list)  # Search keywords for RAG
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Unique constraint: term per target
    __table_args__ = (
        UniqueConstraint('target_id', 'term', name='uq_domain_glossary_target_term'),
    )

    # Relationship
    target = relationship("TargetDatabaseModel", back_populates="domain_glossary")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "term": self.term,
            "full_name": self.full_name,
            "definition": self.definition,
            "category": self.category,
            "formula": self.formula,
            "related_tables": self.related_tables or [],
            "related_columns": self.related_columns or [],
            "examples": self.examples or [],
            "keywords": self.keywords or [],
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ColumnValueCodeModel(Base):
    """ORM model for column_value_codes table.

    Stores the meaning/semantics of specific column values (code values).
    Used to help LLM understand what coded values mean in context.

    Example:
        table_name: "rpt_psi"
        column_name: "qty_category_id"
        code_value: "P"
        display_name: "Production"
        description: "생산량 - 해당 기간 생산된 수량"
    """

    __tablename__ = "column_value_codes"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=True, index=True)
    table_name = Column(String(100), nullable=False, index=True)
    column_name = Column(String(100), nullable=False, index=True)
    code_value = Column(String(100), nullable=False)  # Actual value stored in DB
    display_name = Column(String(200), nullable=True)  # Human-readable name
    description = Column(Text, nullable=True)  # Detailed description
    sort_order = Column(Integer, default=0)  # For ordering codes
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Unique constraint: table + column + code_value per target
    __table_args__ = (
        UniqueConstraint('target_id', 'table_name', 'column_name', 'code_value', name='uq_column_value_codes_target_table_column_value'),
    )

    # Relationship
    target = relationship("TargetDatabaseModel", back_populates="column_value_codes")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "table_name": self.table_name,
            "column_name": self.column_name,
            "code_value": self.code_value,
            "display_name": self.display_name,
            "description": self.description,
            "sort_order": self.sort_order,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class StandardColumnDefinitionModel(Base):
    """ORM model for standard_column_definitions table.

    Stores standard column definitions per target database.
    Used to automatically apply descriptions and FK relationships
    to tables based on column naming patterns.

    Example:
        base_column: "item_id"
        synonyms: ["from_item_id", "to_item_id", "demand_item_id", "mo_item_id"]
        description: "제품코드"
        fk_target_table: "odv_item_master"
        fk_target_column: "item_id"
    """

    __tablename__ = "standard_column_definitions"

    id = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    target_id = Column(PGUUID(as_uuid=True), ForeignKey("target_databases.id", ondelete="CASCADE"), nullable=False, index=True)
    base_column = Column(String(100), nullable=False, index=True)  # Base column name (e.g., item_id)
    synonyms = Column(JSONB, default=list)  # Synonym column names ["from_item_id", "to_item_id", ...]
    description = Column(String(500), nullable=True)  # Column description
    keywords = Column(JSONB, default=list)  # Search keywords
    fk_target_table = Column(String(200), nullable=True)  # FK target table (e.g., odv_item_master)
    fk_target_column = Column(String(100), nullable=True)  # FK target column (e.g., item_id)
    display_column = Column(String(100), nullable=True)  # Display column for JOINs (e.g., item_name)
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Unique constraint: base_column per target
    __table_args__ = (
        UniqueConstraint('target_id', 'base_column', name='uq_standard_columns_target_base'),
    )

    # Relationship
    target = relationship("TargetDatabaseModel")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "target_id": str(self.target_id) if self.target_id else None,
            "base_column": self.base_column,
            "synonyms": self.synonyms or [],
            "description": self.description,
            "keywords": self.keywords or [],
            "fk_target_table": self.fk_target_table,
            "fk_target_column": self.fk_target_column,
            "display_column": self.display_column,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def matches_column(self, column_name: str) -> bool:
        """Check if a column name matches this standard definition."""
        if column_name == self.base_column:
            return True
        return column_name in (self.synonyms or [])
