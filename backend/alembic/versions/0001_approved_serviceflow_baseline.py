"""approved serviceflow baseline

Revision ID: 0001
Revises:
Create Date: 2026-12-27 02:58:44.019186
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column(
            "user_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("username", sa.String(length=60), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_app_user")),
    )
    op.create_index(
        "uq_app_user_email_ci", "app_user", [sa.literal_column("lower(email)")], unique=True
    )
    op.create_index(
        "uq_app_user_username_ci", "app_user", [sa.literal_column("lower(username)")], unique=True
    )
    op.create_table(
        "customer",
        sa.Column(
            "customer_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("customer_code", sa.String(length=20), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("phone_primary", sa.String(length=20), nullable=False),
        sa.Column("phone_secondary", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("address_line", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("customer_id", name=op.f("pk_customer")),
        sa.UniqueConstraint("customer_code", name=op.f("uq_customer_customer_code")),
    )
    op.create_index(op.f("idx_customer_phone_primary"), "customer", ["phone_primary"], unique=False)
    op.create_table(
        "part",
        sa.Column(
            "part_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("sku", sa.String(length=40), nullable=False),
        sa.Column("part_name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit_of_measure", sa.String(length=20), nullable=False),
        sa.Column("reorder_level", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("reorder_level >= 0", name=op.f("ck_part_reorder_level")),
        sa.PrimaryKeyConstraint("part_id", name=op.f("pk_part")),
        sa.UniqueConstraint("sku", name=op.f("uq_part_sku")),
    )
    op.create_table(
        "role",
        sa.Column(
            "role_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("role_name", sa.String(length=30), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "role_name IN ('MANAGER', 'TECHNICIAN', 'FRONT_DESK')",
            name=op.f("ck_role_role_name_allowed"),
        ),
        sa.PrimaryKeyConstraint("role_id", name=op.f("pk_role")),
        sa.UniqueConstraint("role_name", name=op.f("uq_role_role_name")),
    )
    op.create_table(
        "skill",
        sa.Column(
            "skill_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("skill_name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("skill_id", name=op.f("pk_skill")),
        sa.UniqueConstraint("skill_name", name=op.f("uq_skill_skill_name")),
    )
    op.create_table(
        "audit_log",
        sa.Column(
            "audit_log_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action_type", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "old_values",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite"),
            nullable=True,
        ),
        sa.Column(
            "new_values",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite"),
            nullable=True,
        ),
        sa.Column(
            "ip_address",
            postgresql.INET().with_variant(sa.String(length=45), "sqlite"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_audit_log_actor_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("audit_log_id", name=op.f("pk_audit_log")),
    )
    op.create_index(
        "idx_audit_log_actor_created_at",
        "audit_log",
        ["actor_user_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "idx_audit_log_entity_created_at",
        "audit_log",
        ["entity_type", "entity_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "device",
        sa.Column(
            "device_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("device_type", sa.String(length=50), nullable=False),
        sa.Column("brand", sa.String(length=80), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("serial_imei", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customer.customer_id"],
            name=op.f("fk_device_customer_id_customer"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_device")),
        sa.UniqueConstraint(
            "device_id", "customer_id", name=op.f("uq_device_device_id_customer_id")
        ),
        sa.UniqueConstraint("serial_imei", name=op.f("uq_device_serial_imei")),
    )
    op.create_index(op.f("idx_device_customer_id"), "device", ["customer_id"], unique=False)
    op.create_table(
        "technician",
        sa.Column(
            "technician_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("employee_code", sa.String(length=20), nullable=False),
        sa.Column("employment_status", sa.String(length=20), nullable=False),
        sa.Column("joined_at", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "employment_status IN ('ACTIVE', 'INACTIVE', 'ON_LEAVE')",
            name=op.f("ck_technician_employment_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.user_id"],
            name=op.f("fk_technician_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("technician_id", name=op.f("pk_technician")),
        sa.UniqueConstraint("employee_code", name=op.f("uq_technician_employee_code")),
        sa.UniqueConstraint("user_id", name=op.f("uq_technician_user_id")),
    )
    op.create_table(
        "user_role",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["role.role_id"],
            name=op.f("fk_user_role_role_id_role"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.user_id"],
            name=op.f("fk_user_role_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "role_id", name=op.f("pk_user_role")),
    )
    op.create_table(
        "service_request",
        sa.Column(
            "request_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("request_number", sa.String(length=30), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("service_category", sa.String(length=40), nullable=False),
        sa.Column("request_channel", sa.String(length=20), nullable=False),
        sa.Column("reported_issue", sa.Text(), nullable=False),
        sa.Column("service_address", sa.Text(), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("request_status", sa.String(length=25), nullable=False),
        sa.CheckConstraint(
            "request_channel IN ('WALK_IN', 'PHONE', 'OTHER')",
            name=op.f("ck_service_request_request_channel"),
        ),
        sa.CheckConstraint(
            "request_status IN ('NEW', 'UNDER_REVIEW', 'CONVERTED', 'CANCELLED', 'REJECTED')",
            name=op.f("ck_service_request_request_status"),
        ),
        sa.CheckConstraint(
            "service_category IN ('MOBILE_REPAIR', 'DTV_INSTALLATION', 'DTV_REPAIR', 'FOUR_G_INSTALLATION', 'FOUR_G_REPAIR', 'OTHER')",
            name=op.f("ck_service_request_service_category"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_service_request_created_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customer.customer_id"],
            name=op.f("fk_service_request_customer_id_customer"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["device_id", "customer_id"],
            ["device.device_id", "device.customer_id"],
            name=op.f("fk_service_request_device_id_customer_id_device"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("request_id", name=op.f("pk_service_request")),
        sa.UniqueConstraint("request_number", name=op.f("uq_service_request_request_number")),
    )
    op.create_index(
        op.f("idx_service_request_customer_id"),
        "service_request",
        ["customer_id", sa.literal_column("requested_at DESC")],
        unique=False,
    )
    op.create_index(
        op.f("idx_service_request_request_status"),
        "service_request",
        ["request_status", sa.literal_column("requested_at DESC")],
        unique=False,
    )
    op.create_table(
        "stock_location",
        sa.Column(
            "stock_location_id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("technician_id", sa.Uuid(), nullable=True),
        sa.Column("location_name", sa.String(length=100), nullable=False),
        sa.Column("location_type", sa.String(length=25), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.CheckConstraint(
            "(location_type = 'TECHNICIAN_CUSTODY') = (technician_id IS NOT NULL)",
            name=op.f("ck_stock_location_location_consistency"),
        ),
        sa.CheckConstraint(
            "location_type IN ('SHOP', 'TECHNICIAN_CUSTODY')",
            name=op.f("ck_stock_location_location_type"),
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_stock_location_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("stock_location_id", name=op.f("pk_stock_location")),
    )
    op.create_index(
        "uq_active_technician_custody_location",
        "stock_location",
        ["technician_id"],
        unique=True,
        postgresql_where=sa.text("location_type = 'TECHNICIAN_CUSTODY' AND is_active = TRUE"),
    )
    op.create_table(
        "technician_availability",
        sa.Column(
            "availability_id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("technician_id", sa.Uuid(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "day_of_week BETWEEN 0 AND 6", name=op.f("ck_technician_availability_day_of_week")
        ),
        sa.CheckConstraint(
            "effective_to >= effective_from", name=op.f("ck_technician_availability_effective_to")
        ),
        sa.CheckConstraint(
            "start_time < end_time", name=op.f("ck_technician_availability_start_time")
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_technician_availability_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("availability_id", name=op.f("pk_technician_availability")),
    )
    op.create_index(
        op.f("idx_technician_availability_technician_id_day_of_week_effective_from"),
        "technician_availability",
        ["technician_id", "day_of_week", "effective_from"],
        unique=False,
    )
    op.create_table(
        "technician_skill",
        sa.Column("technician_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("proficiency_level", sa.String(length=20), nullable=False),
        sa.CheckConstraint(
            "proficiency_level IN ('BEGINNER', 'INTERMEDIATE', 'ADVANCED', 'EXPERT')",
            name=op.f("ck_technician_skill_proficiency_level"),
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skill.skill_id"],
            name=op.f("fk_technician_skill_skill_id_skill"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_technician_skill_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("technician_id", "skill_id", name=op.f("pk_technician_skill")),
    )
    op.create_table(
        "service_job",
        sa.Column("job_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_number", sa.String(length=30), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("job_type", sa.String(length=40), nullable=False),
        sa.Column("service_mode", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=15), nullable=False),
        sa.Column("current_status", sa.String(length=30), nullable=False),
        sa.Column("estimated_cost", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("final_cost", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("target_completion_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "current_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', 'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
            name=op.f("ck_service_job_current_status"),
        ),
        sa.CheckConstraint(
            "job_type IN ('MOBILE_REPAIR', 'DTV_INSTALLATION', 'DTV_REPAIR', 'FOUR_G_INSTALLATION', 'FOUR_G_REPAIR', 'OTHER')",
            name=op.f("ck_service_job_job_type"),
        ),
        sa.CheckConstraint(
            "priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name=op.f("ck_service_job_priority")
        ),
        sa.CheckConstraint(
            "service_mode IN ('IN_STORE', 'ON_SITE')", name=op.f("ck_service_job_service_mode")
        ),
        sa.CheckConstraint("completed_at >= received_at", name=op.f("ck_service_job_completed_at")),
        sa.CheckConstraint("estimated_cost >= 0", name=op.f("ck_service_job_estimated_cost")),
        sa.CheckConstraint("final_cost >= 0", name=op.f("ck_service_job_final_cost")),
        sa.CheckConstraint(
            "target_completion_at >= received_at", name=op.f("ck_service_job_target_completion_at")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_service_job_created_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["service_request.request_id"],
            name=op.f("fk_service_job_request_id_service_request"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_service_job")),
        sa.UniqueConstraint("job_number", name=op.f("uq_service_job_job_number")),
    )
    op.create_index(
        op.f("idx_service_job_current_status"),
        "service_job",
        ["current_status", sa.literal_column("received_at DESC")],
        unique=False,
    )
    op.create_index(op.f("idx_service_job_request_id"), "service_job", ["request_id"], unique=False)
    op.create_table(
        "stock_balance",
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("stock_location_id", sa.Uuid(), nullable=False),
        sa.Column(
            "quantity_on_hand",
            sa.Numeric(precision=12, scale=3),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity_on_hand >= 0", name=op.f("ck_stock_balance_quantity_on_hand")),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["part.part_id"],
            name=op.f("fk_stock_balance_part_id_part"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["stock_location_id"],
            ["stock_location.stock_location_id"],
            name=op.f("fk_stock_balance_stock_location_id_stock_location"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("part_id", "stock_location_id", name=op.f("pk_stock_balance")),
    )
    op.create_table(
        "appointment",
        sa.Column(
            "appointment_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("technician_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actual_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visit_status", sa.String(length=20), nullable=False),
        sa.Column("customer_confirmation_status", sa.String(length=20), nullable=False),
        sa.Column("outcome_notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "customer_confirmation_status IN ('PENDING', 'CONFIRMED', 'DECLINED', 'NOT_REQUIRED')",
            name=op.f("ck_appointment_customer_confirmation_status"),
        ),
        sa.CheckConstraint(
            "visit_status IN ('SCHEDULED', 'CONFIRMED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'MISSED')",
            name=op.f("ck_appointment_visit_status"),
        ),
        sa.CheckConstraint(
            "actual_end IS NULL OR (actual_start IS NOT NULL AND actual_end >= actual_start)",
            name=op.f("ck_appointment_actual_end"),
        ),
        sa.CheckConstraint(
            "scheduled_start < scheduled_end", name=op.f("ck_appointment_scheduled_start")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_appointment_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["scheduled_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_appointment_scheduled_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_appointment_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("appointment_id", name=op.f("pk_appointment")),
    )
    op.create_index(
        op.f("idx_appointment_job_id_scheduled_start"),
        "appointment",
        ["job_id", "scheduled_start"],
        unique=False,
    )
    op.create_index(
        op.f("idx_appointment_technician_id_scheduled_start_scheduled_end"),
        "appointment",
        ["technician_id", "scheduled_start", "scheduled_end"],
        unique=False,
    )
    op.create_table(
        "diagnosis",
        sa.Column(
            "diagnosis_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("technician_id", sa.Uuid(), nullable=False),
        sa.Column("findings", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=True),
        sa.Column("work_performed", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "diagnosed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_diagnosis_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_diagnosis_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("diagnosis_id", name=op.f("pk_diagnosis")),
    )
    op.create_index(
        op.f("idx_diagnosis_job_id"),
        "diagnosis",
        ["job_id", sa.literal_column("diagnosed_at DESC")],
        unique=False,
    )
    op.create_table(
        "job_status_history",
        sa.Column(
            "history_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("changed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=30), nullable=True),
        sa.Column("new_status", sa.String(length=30), nullable=False),
        sa.Column("change_note", sa.Text(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "new_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', 'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
            name=op.f("ck_job_status_history_new_status"),
        ),
        sa.CheckConstraint(
            "previous_status IN ('CREATED', 'AWAITING_CUSTOMER_APPROVAL', 'APPROVED', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'CLOSED')",
            name=op.f("ck_job_status_history_previous_status"),
        ),
        sa.ForeignKeyConstraint(
            ["changed_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_job_status_history_changed_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_job_status_history_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("history_id", name=op.f("pk_job_status_history")),
    )
    op.create_index(
        op.f("idx_job_status_history_job_id"),
        "job_status_history",
        ["job_id", sa.literal_column("changed_at DESC")],
        unique=False,
    )
    op.create_table(
        "part_request",
        sa.Column(
            "part_request_id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_technician_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("request_status", sa.String(length=20), nullable=False),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "request_status IN ('PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED', 'CANCELLED')",
            name=op.f("ck_part_request_request_status"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_part_request_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_part_request_requested_by_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_part_request_reviewed_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("part_request_id", name=op.f("pk_part_request")),
    )
    op.create_index(op.f("idx_part_request_job_id"), "part_request", ["job_id"], unique=False)
    op.create_index(
        op.f("idx_part_request_request_status"),
        "part_request",
        ["request_status", sa.literal_column("requested_at DESC")],
        unique=False,
    )
    op.create_table(
        "payment",
        sa.Column(
            "payment_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("received_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("payment_method", sa.String(length=20), nullable=False),
        sa.Column("payment_status", sa.String(length=20), nullable=False),
        sa.Column("transaction_reference", sa.String(length=100), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "payment_method IN ('CASH', 'CARD', 'BANK_TRANSFER', 'OTHER')",
            name=op.f("ck_payment_payment_method"),
        ),
        sa.CheckConstraint(
            "payment_status IN ('PENDING', 'COMPLETED', 'FAILED', 'REFUNDED', 'VOID')",
            name=op.f("ck_payment_payment_status"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_amount")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_payment_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["received_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_payment_received_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("payment_id", name=op.f("pk_payment")),
    )
    op.create_index(
        op.f("idx_payment_job_id_payment_status_paid_at"),
        "payment",
        ["job_id", "payment_status", "paid_at"],
        unique=False,
    )
    op.create_table(
        "technician_assignment",
        sa.Column(
            "assignment_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("technician_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_role", sa.String(length=20), nullable=False),
        sa.Column("assignment_status", sa.String(length=20), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "assignment_role IN ('PRIMARY', 'ASSISTANT')",
            name=op.f("ck_technician_assignment_assignment_role"),
        ),
        sa.CheckConstraint(
            "assignment_status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')",
            name=op.f("ck_technician_assignment_assignment_status"),
        ),
        sa.CheckConstraint(
            "unassigned_at >= assigned_at", name=op.f("ck_technician_assignment_unassigned_at")
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_technician_assignment_assigned_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_technician_assignment_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_technician_assignment_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("assignment_id", name=op.f("pk_technician_assignment")),
    )
    op.create_index(
        op.f("idx_technician_assignment_technician_id_assignment_status"),
        "technician_assignment",
        ["technician_id", "assignment_status"],
        unique=False,
    )
    op.create_index(
        "uq_active_job_technician",
        "technician_assignment",
        ["job_id", "technician_id"],
        unique=True,
        postgresql_where=sa.text("assignment_status = 'ACTIVE'"),
    )
    op.create_table(
        "warranty",
        sa.Column(
            "warranty_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("service_job_id", sa.Uuid(), nullable=True),
        sa.Column("warranty_type", sa.String(length=30), nullable=False),
        sa.Column("warranty_start", sa.Date(), nullable=False),
        sa.Column("warranty_end", sa.Date(), nullable=False),
        sa.Column("terms", sa.Text(), nullable=True),
        sa.Column("warranty_status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "warranty_status IN ('ACTIVE', 'EXPIRED', 'VOID', 'CLAIMED')",
            name=op.f("ck_warranty_warranty_status"),
        ),
        sa.CheckConstraint(
            "warranty_type IN ('DEVICE', 'REPAIR', 'SERVICE')",
            name=op.f("ck_warranty_warranty_type"),
        ),
        sa.CheckConstraint(
            "device_id IS NOT NULL OR service_job_id IS NOT NULL",
            name=op.f("ck_warranty_device_id"),
        ),
        sa.CheckConstraint("warranty_end >= warranty_start", name=op.f("ck_warranty_warranty_end")),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["device.device_id"],
            name=op.f("fk_warranty_device_id_device"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["service_job_id"],
            ["service_job.job_id"],
            name=op.f("fk_warranty_service_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("warranty_id", name=op.f("pk_warranty")),
    )
    op.create_table(
        "part_issue",
        sa.Column(
            "part_issue_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("part_request_id", sa.Uuid(), nullable=False),
        sa.Column("issued_to_technician_id", sa.Uuid(), nullable=False),
        sa.Column("source_location_id", sa.Uuid(), nullable=False),
        sa.Column("destination_location_id", sa.Uuid(), nullable=False),
        sa.Column("issued_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "source_location_id <> destination_location_id",
            name=op.f("ck_part_issue_source_location_id"),
        ),
        sa.ForeignKeyConstraint(
            ["destination_location_id"],
            ["stock_location.stock_location_id"],
            name=op.f("fk_part_issue_destination_location_id_stock_location"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["issued_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_part_issue_issued_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["issued_to_technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_part_issue_issued_to_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["part_request_id"],
            ["part_request.part_request_id"],
            name=op.f("fk_part_issue_part_request_id_part_request"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_location_id"],
            ["stock_location.stock_location_id"],
            name=op.f("fk_part_issue_source_location_id_stock_location"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("part_issue_id", name=op.f("pk_part_issue")),
    )
    op.create_index(
        op.f("idx_part_issue_part_request_id_issued_at"),
        "part_issue",
        ["part_request_id", "issued_at"],
        unique=False,
    )
    op.create_table(
        "part_request_item",
        sa.Column(
            "request_item_id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("part_request_id", sa.Uuid(), nullable=False),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("requested_quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column(
            "approved_quantity",
            sa.Numeric(precision=12, scale=3),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("item_status", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "item_status IN ('PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED')",
            name=op.f("ck_part_request_item_item_status"),
        ),
        sa.CheckConstraint(
            "approved_quantity BETWEEN 0 AND requested_quantity",
            name=op.f("ck_part_request_item_approved_quantity"),
        ),
        sa.CheckConstraint(
            "requested_quantity > 0", name=op.f("ck_part_request_item_requested_quantity")
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["part.part_id"],
            name=op.f("fk_part_request_item_part_id_part"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["part_request_id"],
            ["part_request.part_request_id"],
            name=op.f("fk_part_request_item_part_request_id_part_request"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("request_item_id", name=op.f("pk_part_request_item")),
        sa.UniqueConstraint(
            "part_request_id", "part_id", name=op.f("uq_part_request_item_part_request_id_part_id")
        ),
    )
    op.create_table(
        "part_issue_item",
        sa.Column(
            "issue_item_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("part_issue_id", sa.Uuid(), nullable=False),
        sa.Column("request_item_id", sa.Uuid(), nullable=False),
        sa.Column("issued_quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.CheckConstraint("issued_quantity > 0", name=op.f("ck_part_issue_item_issued_quantity")),
        sa.ForeignKeyConstraint(
            ["part_issue_id"],
            ["part_issue.part_issue_id"],
            name=op.f("fk_part_issue_item_part_issue_id_part_issue"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["request_item_id"],
            ["part_request_item.request_item_id"],
            name=op.f("fk_part_issue_item_request_item_id_part_request_item"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("issue_item_id", name=op.f("pk_part_issue_item")),
        sa.UniqueConstraint(
            "part_issue_id",
            "request_item_id",
            name=op.f("uq_part_issue_item_part_issue_id_request_item_id"),
        ),
    )
    op.create_index(
        op.f("idx_part_issue_item_request_item_id"),
        "part_issue_item",
        ["request_item_id"],
        unique=False,
    )
    op.create_table(
        "part_return",
        sa.Column(
            "part_return_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("part_issue_id", sa.Uuid(), nullable=False),
        sa.Column("returned_by_technician_id", sa.Uuid(), nullable=False),
        sa.Column("received_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "returned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["part_issue_id"],
            ["part_issue.part_issue_id"],
            name=op.f("fk_part_return_part_issue_id_part_issue"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["received_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_part_return_received_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["returned_by_technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_part_return_returned_by_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("part_return_id", name=op.f("pk_part_return")),
    )
    op.create_table(
        "part_consumption",
        sa.Column(
            "consumption_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("issue_item_id", sa.Uuid(), nullable=False),
        sa.Column("consumed_by_technician_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("consumed_quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "consumed_quantity > 0", name=op.f("ck_part_consumption_consumed_quantity")
        ),
        sa.ForeignKeyConstraint(
            ["consumed_by_technician_id"],
            ["technician.technician_id"],
            name=op.f("fk_part_consumption_consumed_by_technician_id_technician"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["issue_item_id"],
            ["part_issue_item.issue_item_id"],
            name=op.f("fk_part_consumption_issue_item_id_part_issue_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_part_consumption_recorded_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("consumption_id", name=op.f("pk_part_consumption")),
    )
    op.create_index(
        op.f("idx_part_consumption_issue_item_id_consumed_at"),
        "part_consumption",
        ["issue_item_id", "consumed_at"],
        unique=False,
    )
    op.create_table(
        "part_return_item",
        sa.Column(
            "return_item_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("part_return_id", sa.Uuid(), nullable=False),
        sa.Column("issue_item_id", sa.Uuid(), nullable=False),
        sa.Column("returned_quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("item_condition", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "item_condition IN ('GOOD', 'DAMAGED', 'DEFECTIVE')",
            name=op.f("ck_part_return_item_item_condition"),
        ),
        sa.CheckConstraint(
            "returned_quantity > 0", name=op.f("ck_part_return_item_returned_quantity")
        ),
        sa.ForeignKeyConstraint(
            ["issue_item_id"],
            ["part_issue_item.issue_item_id"],
            name=op.f("fk_part_return_item_issue_item_id_part_issue_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["part_return_id"],
            ["part_return.part_return_id"],
            name=op.f("fk_part_return_item_part_return_id_part_return"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("return_item_id", name=op.f("pk_part_return_item")),
    )
    op.create_index(
        op.f("idx_part_return_item_issue_item_id"),
        "part_return_item",
        ["issue_item_id"],
        unique=False,
    )
    op.create_table(
        "stock_movement",
        sa.Column(
            "movement_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("from_location_id", sa.Uuid(), nullable=True),
        sa.Column("to_location_id", sa.Uuid(), nullable=True),
        sa.Column("related_job_id", sa.Uuid(), nullable=True),
        sa.Column("issue_item_id", sa.Uuid(), nullable=True),
        sa.Column("consumption_id", sa.Uuid(), nullable=True),
        sa.Column("return_item_id", sa.Uuid(), nullable=True),
        sa.Column("performed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("movement_type", sa.String(length=20), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("reference_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "movement_type IN ('RECEIPT', 'ISSUE', 'CONSUMPTION', 'RETURN', 'TRANSFER', 'DAMAGE', 'ADJUSTMENT')",
            name=op.f("ck_stock_movement_movement_type"),
        ),
        sa.CheckConstraint(
            "from_location_id <> to_location_id",
            name=op.f("ck_stock_movement_location_consistency"),
        ),
        sa.CheckConstraint(
            "from_location_id IS NOT NULL OR to_location_id IS NOT NULL",
            name=op.f("ck_stock_movement_from_location_id"),
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_stock_movement_quantity")),
        sa.ForeignKeyConstraint(
            ["consumption_id"],
            ["part_consumption.consumption_id"],
            name=op.f("fk_stock_movement_consumption_id_part_consumption"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["from_location_id"],
            ["stock_location.stock_location_id"],
            name=op.f("fk_stock_movement_from_location_id_stock_location"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["issue_item_id"],
            ["part_issue_item.issue_item_id"],
            name=op.f("fk_stock_movement_issue_item_id_part_issue_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["part.part_id"],
            name=op.f("fk_stock_movement_part_id_part"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["performed_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_stock_movement_performed_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["related_job_id"],
            ["service_job.job_id"],
            name=op.f("fk_stock_movement_related_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["return_item_id"],
            ["part_return_item.return_item_id"],
            name=op.f("fk_stock_movement_return_item_id_part_return_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["to_location_id"],
            ["stock_location.stock_location_id"],
            name=op.f("fk_stock_movement_to_location_id_stock_location"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("movement_id", name=op.f("pk_stock_movement")),
    )
    op.create_index(
        op.f("idx_stock_movement_from_location_id"),
        "stock_movement",
        ["from_location_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        op.f("idx_stock_movement_part_id"),
        "stock_movement",
        ["part_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        op.f("idx_stock_movement_related_job_id"),
        "stock_movement",
        ["related_job_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        op.f("idx_stock_movement_to_location_id"),
        "stock_movement",
        ["to_location_id", sa.literal_column("created_at DESC")],
        unique=False,
    )

    op.execute(
        "INSERT INTO role (role_name) VALUES ('MANAGER'), ('TECHNICIAN'), ('FRONT_DESK') "
        "ON CONFLICT (role_name) DO NOTHING"
    )


def downgrade() -> None:
    op.drop_index(op.f("idx_stock_movement_to_location_id"), table_name="stock_movement")
    op.drop_index(op.f("idx_stock_movement_related_job_id"), table_name="stock_movement")
    op.drop_index(op.f("idx_stock_movement_part_id"), table_name="stock_movement")
    op.drop_index(op.f("idx_stock_movement_from_location_id"), table_name="stock_movement")
    op.drop_table("stock_movement")
    op.drop_index(op.f("idx_part_return_item_issue_item_id"), table_name="part_return_item")
    op.drop_table("part_return_item")
    op.drop_index(
        op.f("idx_part_consumption_issue_item_id_consumed_at"), table_name="part_consumption"
    )
    op.drop_table("part_consumption")
    op.drop_table("part_return")
    op.drop_index(op.f("idx_part_issue_item_request_item_id"), table_name="part_issue_item")
    op.drop_table("part_issue_item")
    op.drop_table("part_request_item")
    op.drop_index(op.f("idx_part_issue_part_request_id_issued_at"), table_name="part_issue")
    op.drop_table("part_issue")
    op.drop_table("warranty")
    op.drop_index(
        "uq_active_job_technician",
        table_name="technician_assignment",
        postgresql_where=sa.text("assignment_status = 'ACTIVE'"),
    )
    op.drop_index(
        op.f("idx_technician_assignment_technician_id_assignment_status"),
        table_name="technician_assignment",
    )
    op.drop_table("technician_assignment")
    op.drop_index(op.f("idx_payment_job_id_payment_status_paid_at"), table_name="payment")
    op.drop_table("payment")
    op.drop_index(op.f("idx_part_request_request_status"), table_name="part_request")
    op.drop_index(op.f("idx_part_request_job_id"), table_name="part_request")
    op.drop_table("part_request")
    op.drop_index(op.f("idx_job_status_history_job_id"), table_name="job_status_history")
    op.drop_table("job_status_history")
    op.drop_index(op.f("idx_diagnosis_job_id"), table_name="diagnosis")
    op.drop_table("diagnosis")
    op.drop_index(
        op.f("idx_appointment_technician_id_scheduled_start_scheduled_end"),
        table_name="appointment",
    )
    op.drop_index(op.f("idx_appointment_job_id_scheduled_start"), table_name="appointment")
    op.drop_table("appointment")
    op.drop_table("stock_balance")
    op.drop_index(op.f("idx_service_job_request_id"), table_name="service_job")
    op.drop_index(op.f("idx_service_job_current_status"), table_name="service_job")
    op.drop_table("service_job")
    op.drop_table("technician_skill")
    op.drop_index(
        op.f("idx_technician_availability_technician_id_day_of_week_effective_from"),
        table_name="technician_availability",
    )
    op.drop_table("technician_availability")
    op.drop_index(
        "uq_active_technician_custody_location",
        table_name="stock_location",
        postgresql_where=sa.text("location_type = 'TECHNICIAN_CUSTODY' AND is_active = TRUE"),
    )
    op.drop_table("stock_location")
    op.drop_index(op.f("idx_service_request_request_status"), table_name="service_request")
    op.drop_index(op.f("idx_service_request_customer_id"), table_name="service_request")
    op.drop_table("service_request")
    op.drop_table("user_role")
    op.drop_table("technician")
    op.drop_index(op.f("idx_device_customer_id"), table_name="device")
    op.drop_table("device")
    op.drop_index("idx_audit_log_entity_created_at", table_name="audit_log")
    op.drop_index("idx_audit_log_actor_created_at", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("skill")
    op.drop_table("role")
    op.drop_table("part")
    op.drop_index(op.f("idx_customer_phone_primary"), table_name="customer")
    op.drop_table("customer")
    op.drop_index("uq_app_user_username_ci", table_name="app_user")
    op.drop_index("uq_app_user_email_ci", table_name="app_user")
    op.drop_table("app_user")
