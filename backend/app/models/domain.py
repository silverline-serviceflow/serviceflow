"""Approved domain tables shared by Alembic and future ORM mappings."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    desc,
    text,
)

from app.db.base import Base

customer = Table(
    "customer",
    Base.metadata,
    Column("customer_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("customer_code", String(20), nullable=False, unique=True),
    Column("full_name", String(150), nullable=False),
    Column("phone_primary", String(20), nullable=False),
    Column("phone_secondary", String(20)),
    Column("email", String(254)),
    Column("address_line", String(255)),
    Column("city", String(100)),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Index(None, "phone_primary"),
)

device = Table(
    "device",
    Base.metadata,
    Column("device_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "customer_id", Uuid, ForeignKey("customer.customer_id", ondelete="RESTRICT"), nullable=False
    ),
    Column("device_type", String(50), nullable=False),
    Column("brand", String(80)),
    Column("model", String(100)),
    Column("serial_imei", String(100), unique=True),
    Column("notes", Text),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    UniqueConstraint("device_id", "customer_id"),
    Index(None, "customer_id"),
)

service_request = Table(
    "service_request",
    Base.metadata,
    Column("request_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("request_number", String(30), nullable=False, unique=True),
    Column(
        "customer_id", Uuid, ForeignKey("customer.customer_id", ondelete="RESTRICT"), nullable=False
    ),
    Column("device_id", Uuid),
    Column(
        "created_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("service_category", String(40), nullable=False),
    Column("request_channel", String(20), nullable=False),
    Column("reported_issue", Text, nullable=False),
    Column("service_address", Text),
    Column(
        "requested_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("request_status", String(25), nullable=False),
    CheckConstraint(
        "service_category IN ('MOBILE_REPAIR', "
        "'DTV_INSTALLATION', 'DTV_REPAIR', 'FOUR_G_INSTALLATION', 'FOUR_G_REPAIR', 'OTHER')",
        name="service_category",
    ),
    CheckConstraint("request_channel IN ('WALK_IN', 'PHONE', 'OTHER')", name="request_channel"),
    CheckConstraint(
        "request_status IN ('NEW', 'UNDER_REVIEW', 'CONVERTED', 'CANCELLED', 'REJECTED')",
        name="request_status",
    ),
    ForeignKeyConstraint(
        ["device_id", "customer_id"],
        ["device.device_id", "device.customer_id"],
        ondelete="RESTRICT",
    ),
    Index(None, "customer_id", desc("requested_at")),
    Index(None, "request_status", desc("requested_at")),
)

service_job = Table(
    "service_job",
    Base.metadata,
    Column("job_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_number", String(30), nullable=False, unique=True),
    Column(
        "request_id",
        Uuid,
        ForeignKey("service_request.request_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "created_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("job_type", String(40), nullable=False),
    Column("service_mode", String(20), nullable=False),
    Column("priority", String(15), nullable=False),
    Column("current_status", String(30), nullable=False),
    Column("estimated_cost", Numeric(12, 2)),
    Column("final_cost", Numeric(12, 2)),
    Column(
        "received_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("target_completion_at", DateTime(timezone=True)),
    Column("completed_at", DateTime(timezone=True)),
    Column("notes", Text),
    CheckConstraint("target_completion_at >= received_at", name="target_completion_at"),
    CheckConstraint("completed_at >= received_at", name="completed_at"),
    CheckConstraint(
        "job_type IN ('MOBILE_REPAIR', 'DTV_INSTALLATION', "
        "'DTV_REPAIR', 'FOUR_G_INSTALLATION', 'FOUR_G_REPAIR', 'OTHER')",
        name="job_type",
    ),
    CheckConstraint("service_mode IN ('IN_STORE', 'ON_SITE')", name="service_mode"),
    CheckConstraint("priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name="priority"),
    CheckConstraint(
        "current_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', "
        "'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
        name="current_status",
    ),
    CheckConstraint("estimated_cost >= 0", name="estimated_cost"),
    CheckConstraint("final_cost >= 0", name="final_cost"),
    Index(None, "current_status", desc("received_at")),
    Index(None, "request_id"),
)

job_status_history = Table(
    "job_status_history",
    Base.metadata,
    Column("history_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "changed_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("previous_status", String(30)),
    Column("new_status", String(30), nullable=False),
    Column("change_note", Text),
    Column(
        "changed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint(
        "new_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', "
        "'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
        name="new_status",
    ),
    CheckConstraint(
        "previous_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', "
        "'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
        name="previous_status",
    ),
    Index(None, "job_id", desc("changed_at")),
)

diagnosis = Table(
    "diagnosis",
    Base.metadata,
    Column("diagnosis_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("findings", Text, nullable=False),
    Column("recommended_action", Text),
    Column("work_performed", Text),
    Column("notes", Text),
    Column(
        "diagnosed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Index(None, "job_id", desc("diagnosed_at")),
)

job_handover = Table(
    "job_handover",
    Base.metadata,
    Column("handover_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "job_id",
        Uuid,
        ForeignKey("service_job.job_id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    ),
    Column(
        "recorded_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("received_by_name", String(150), nullable=False),
    Column("outcome", String(20), nullable=False),
    Column("note", Text),
    Column(
        "handed_over_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint("outcome IN ('RESOLVED', 'NOT_RESOLVED')", name="outcome"),
)

technician = Table(
    "technician",
    Base.metadata,
    Column("technician_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    ),
    Column("employee_code", String(20), nullable=False, unique=True),
    Column("employment_status", String(20), nullable=False),
    Column("joined_at", Date),
    CheckConstraint(
        "employment_status IN ('ACTIVE', 'INACTIVE', 'ON_LEAVE')", name="employment_status"
    ),
)

technician_assignment = Table(
    "technician_assignment",
    Base.metadata,
    Column("assignment_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "assigned_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("assignment_role", String(20), nullable=False),
    Column("assignment_status", String(20), nullable=False),
    Column(
        "assigned_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("unassigned_at", DateTime(timezone=True)),
    CheckConstraint("unassigned_at >= assigned_at", name="unassigned_at"),
    CheckConstraint("assignment_role IN ('PRIMARY', 'ASSISTANT')", name="assignment_role"),
    CheckConstraint(
        "assignment_status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')", name="assignment_status"
    ),
    Index(
        "uq_active_job_technician",
        "job_id",
        "technician_id",
        unique=True,
        postgresql_where=text("assignment_status = 'ACTIVE'"),
    ),
    Index(None, "technician_id", "assignment_status"),
)

technician_availability = Table(
    "technician_availability",
    Base.metadata,
    Column("availability_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("day_of_week", SmallInteger, nullable=False),
    Column("start_time", Time, nullable=False),
    Column("end_time", Time, nullable=False),
    Column("effective_from", Date, nullable=False),
    Column("effective_to", Date),
    CheckConstraint("day_of_week BETWEEN 0 AND 6", name="day_of_week"),
    CheckConstraint("start_time < end_time", name="start_time"),
    CheckConstraint("effective_to >= effective_from", name="effective_to"),
    Index(None, "technician_id", "day_of_week", "effective_from"),
)

skill = Table(
    "skill",
    Base.metadata,
    Column("skill_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("skill_name", String(100), nullable=False, unique=True),
    Column("description", Text),
)

technician_skill = Table(
    "technician_skill",
    Base.metadata,
    Column(
        "technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("skill_id", Uuid, ForeignKey("skill.skill_id", ondelete="RESTRICT"), primary_key=True),
    Column("proficiency_level", String(20), nullable=False),
    CheckConstraint(
        "proficiency_level IN ('BEGINNER', 'INTERMEDIATE', 'ADVANCED', 'EXPERT')",
        name="proficiency_level",
    ),
)

appointment = Table(
    "appointment",
    Base.metadata,
    Column("appointment_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "scheduled_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("scheduled_start", DateTime(timezone=True), nullable=False),
    Column("scheduled_end", DateTime(timezone=True), nullable=False),
    Column("actual_start", DateTime(timezone=True)),
    Column("actual_end", DateTime(timezone=True)),
    Column("visit_status", String(20), nullable=False),
    Column("customer_confirmation_status", String(20), nullable=False),
    Column("outcome_notes", Text),
    CheckConstraint("scheduled_start < scheduled_end", name="scheduled_start"),
    CheckConstraint(
        "actual_end IS NULL OR (actual_start IS NOT NULL AND actual_end >= actual_start)",
        name="actual_end",
    ),
    CheckConstraint(
        "visit_status IN ('SCHEDULED', 'CONFIRMED', "
        "'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'MISSED')",
        name="visit_status",
    ),
    CheckConstraint(
        "customer_confirmation_status IN ('PENDING', 'CONFIRMED', 'DECLINED', 'NOT_REQUIRED')",
        name="customer_confirmation_status",
    ),
    Index(None, "technician_id", "scheduled_start", "scheduled_end"),
    Index(None, "job_id", "scheduled_start"),
)

part = Table(
    "part",
    Base.metadata,
    Column("part_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("sku", String(40), nullable=False, unique=True),
    Column("part_name", String(150), nullable=False),
    Column("description", Text),
    Column("unit_of_measure", String(20), nullable=False),
    Column("reorder_level", Numeric(12, 3), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("TRUE")),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint("reorder_level >= 0", name="reorder_level"),
)

stock_location = Table(
    "stock_location",
    Base.metadata,
    Column("stock_location_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("technician_id", Uuid, ForeignKey("technician.technician_id", ondelete="RESTRICT")),
    Column("location_name", String(100), nullable=False),
    Column("location_type", String(25), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("TRUE")),
    CheckConstraint(
        "(location_type = 'TECHNICIAN_CUSTODY') = (technician_id IS NOT NULL)",
        name="location_consistency",
    ),
    CheckConstraint("location_type IN ('SHOP', 'TECHNICIAN_CUSTODY')", name="location_type"),
    Index(
        "uq_active_technician_custody_location",
        "technician_id",
        unique=True,
        postgresql_where=text("location_type = 'TECHNICIAN_CUSTODY' AND is_active = TRUE"),
    ),
)

stock_balance = Table(
    "stock_balance",
    Base.metadata,
    Column("part_id", Uuid, ForeignKey("part.part_id", ondelete="RESTRICT"), primary_key=True),
    Column(
        "stock_location_id",
        Uuid,
        ForeignKey("stock_location.stock_location_id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("quantity_on_hand", Numeric(12, 3), nullable=False, server_default=text("0")),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint("quantity_on_hand >= 0", name="quantity_on_hand"),
)

part_request = Table(
    "part_request",
    Base.metadata,
    Column("part_request_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "requested_by_technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("reviewed_by_user_id", Uuid, ForeignKey("app_user.user_id", ondelete="RESTRICT")),
    Column("request_status", String(20), nullable=False),
    Column(
        "requested_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("review_note", Text),
    CheckConstraint(
        "request_status IN ('PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED', 'CANCELLED')",
        name="request_status",
    ),
    Index(None, "request_status", desc("requested_at")),
    Index(None, "job_id"),
)

part_request_item = Table(
    "part_request_item",
    Base.metadata,
    Column("request_item_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "part_request_id",
        Uuid,
        ForeignKey("part_request.part_request_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("part_id", Uuid, ForeignKey("part.part_id", ondelete="RESTRICT"), nullable=False),
    Column("requested_quantity", Numeric(12, 3), nullable=False),
    Column("approved_quantity", Numeric(12, 3), nullable=False, server_default=text("0")),
    Column("item_status", String(20), nullable=False),
    Column("notes", Text),
    CheckConstraint("approved_quantity BETWEEN 0 AND requested_quantity", name="approved_quantity"),
    CheckConstraint(
        "item_status IN ('PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED')",
        name="item_status",
    ),
    CheckConstraint("requested_quantity > 0", name="requested_quantity"),
    UniqueConstraint("part_request_id", "part_id"),
)

part_issue = Table(
    "part_issue",
    Base.metadata,
    Column("part_issue_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "part_request_id",
        Uuid,
        ForeignKey("part_request.part_request_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "issued_to_technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "source_location_id",
        Uuid,
        ForeignKey("stock_location.stock_location_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "destination_location_id",
        Uuid,
        ForeignKey("stock_location.stock_location_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "issued_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "issued_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("notes", Text),
    CheckConstraint("source_location_id <> destination_location_id", name="source_location_id"),
    Index(None, "part_request_id", "issued_at"),
)

part_issue_item = Table(
    "part_issue_item",
    Base.metadata,
    Column("issue_item_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "part_issue_id",
        Uuid,
        ForeignKey("part_issue.part_issue_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "request_item_id",
        Uuid,
        ForeignKey("part_request_item.request_item_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("issued_quantity", Numeric(12, 3), nullable=False),
    CheckConstraint("issued_quantity > 0", name="issued_quantity"),
    UniqueConstraint("part_issue_id", "request_item_id"),
    Index(None, "request_item_id"),
)

part_consumption = Table(
    "part_consumption",
    Base.metadata,
    Column("consumption_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "issue_item_id",
        Uuid,
        ForeignKey("part_issue_item.issue_item_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "consumed_by_technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "recorded_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("consumed_quantity", Numeric(12, 3), nullable=False),
    Column(
        "consumed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("notes", Text),
    CheckConstraint("consumed_quantity > 0", name="consumed_quantity"),
    Index(None, "issue_item_id", "consumed_at"),
)

part_return = Table(
    "part_return",
    Base.metadata,
    Column("part_return_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "part_issue_id",
        Uuid,
        ForeignKey("part_issue.part_issue_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "returned_by_technician_id",
        Uuid,
        ForeignKey("technician.technician_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "received_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "returned_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("notes", Text),
)

part_return_item = Table(
    "part_return_item",
    Base.metadata,
    Column("return_item_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column(
        "part_return_id",
        Uuid,
        ForeignKey("part_return.part_return_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "issue_item_id",
        Uuid,
        ForeignKey("part_issue_item.issue_item_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("returned_quantity", Numeric(12, 3), nullable=False),
    Column("item_condition", String(20), nullable=False),
    Column("notes", Text),
    CheckConstraint("item_condition IN ('GOOD', 'DAMAGED', 'DEFECTIVE')", name="item_condition"),
    CheckConstraint("returned_quantity > 0", name="returned_quantity"),
    Index(None, "issue_item_id"),
)

stock_movement = Table(
    "stock_movement",
    Base.metadata,
    Column("movement_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("part_id", Uuid, ForeignKey("part.part_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "from_location_id",
        Uuid,
        ForeignKey("stock_location.stock_location_id", ondelete="RESTRICT"),
    ),
    Column(
        "to_location_id", Uuid, ForeignKey("stock_location.stock_location_id", ondelete="RESTRICT")
    ),
    Column("related_job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT")),
    Column("issue_item_id", Uuid, ForeignKey("part_issue_item.issue_item_id", ondelete="RESTRICT")),
    Column(
        "consumption_id", Uuid, ForeignKey("part_consumption.consumption_id", ondelete="RESTRICT")
    ),
    Column(
        "return_item_id", Uuid, ForeignKey("part_return_item.return_item_id", ondelete="RESTRICT")
    ),
    Column(
        "performed_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("movement_type", String(20), nullable=False),
    Column("quantity", Numeric(12, 3), nullable=False),
    Column("reference_note", Text),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint(
        "from_location_id IS NOT NULL OR to_location_id IS NOT NULL", name="from_location_id"
    ),
    CheckConstraint("from_location_id <> to_location_id", name="location_consistency"),
    CheckConstraint(
        "movement_type IN ('RECEIPT', 'ISSUE', "
        "'CONSUMPTION', 'RETURN', 'TRANSFER', 'DAMAGE', 'ADJUSTMENT')",
        name="movement_type",
    ),
    CheckConstraint("quantity > 0", name="quantity"),
    Index(None, "part_id", desc("created_at")),
    Index(None, "related_job_id", desc("created_at")),
    Index(None, "from_location_id", desc("created_at")),
    Index(None, "to_location_id", desc("created_at")),
)

warranty = Table(
    "warranty",
    Base.metadata,
    Column("warranty_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("device_id", Uuid, ForeignKey("device.device_id", ondelete="RESTRICT")),
    Column("service_job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT")),
    Column("warranty_type", String(30), nullable=False),
    Column("warranty_start", Date, nullable=False),
    Column("warranty_end", Date, nullable=False),
    Column("terms", Text),
    Column("warranty_status", String(20), nullable=False),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint("device_id IS NOT NULL OR service_job_id IS NOT NULL", name="device_id"),
    CheckConstraint("warranty_end >= warranty_start", name="warranty_end"),
    CheckConstraint("warranty_type IN ('DEVICE', 'REPAIR', 'SERVICE')", name="warranty_type"),
    CheckConstraint(
        "warranty_status IN ('ACTIVE', 'EXPIRED', 'VOID', 'CLAIMED')", name="warranty_status"
    ),
)

payment = Table(
    "payment",
    Base.metadata,
    Column("payment_id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("job_id", Uuid, ForeignKey("service_job.job_id", ondelete="RESTRICT"), nullable=False),
    Column(
        "received_by_user_id",
        Uuid,
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("payment_method", String(20), nullable=False),
    Column("payment_status", String(20), nullable=False),
    Column("transaction_reference", String(100)),
    Column("paid_at", DateTime(timezone=True)),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    CheckConstraint(
        "payment_method IN ('CASH', 'CARD', 'BANK_TRANSFER', 'OTHER')", name="payment_method"
    ),
    CheckConstraint(
        "payment_status IN ('PENDING', 'COMPLETED', 'FAILED', 'REFUNDED', 'VOID')",
        name="payment_status",
    ),
    CheckConstraint("amount > 0", name="amount"),
    Index(None, "job_id", "payment_status", "paid_at"),
)
