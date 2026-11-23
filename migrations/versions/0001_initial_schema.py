"""Create the initial AquaPlants relational schema."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

UUID_DEFAULT = sa.text("gen_random_uuid()")
NOW_DEFAULT = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=32), nullable=False, unique=True),
    )
    op.create_table(
        "permissions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=80), nullable=False, unique=True),
    )
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW_DEFAULT),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "permission_id",
            sa.Integer(),
            sa.ForeignKey("permissions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_table(
        "user_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_jti", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "password_recoveries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "installations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("location", sa.String(length=255)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "crops",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("installation_id", UUID(as_uuid=True), sa.ForeignKey("installations.id"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("species", sa.String(length=120)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW_DEFAULT),
    )
    op.create_table(
        "user_crops",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "devices",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("installation_id", UUID(as_uuid=True), sa.ForeignKey("installations.id"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("api_key_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="offline"),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW_DEFAULT),
    )
    op.create_table(
        "sensors",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("device_id", UUID(as_uuid=True), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id"), nullable=False),
        sa.Column("variable", sa.String(length=40), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "threshold_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variable", sa.String(length=40), nullable=False),
        sa.Column("minimum", sa.Float(), nullable=False),
        sa.Column("maximum", sa.Float(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("minimum < maximum", name="ck_threshold_range"),
    )
    op.create_table(
        "alerts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id"), nullable=False),
        sa.Column("sensor_id", UUID(as_uuid=True), sa.ForeignKey("sensors.id"), nullable=False),
        sa.Column("measurement_id", sa.String(length=64), nullable=False),
        sa.Column("variable", sa.String(length=40), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW_DEFAULT),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("acknowledged_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_table(
        "alert_notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("alert_id", UUID(as_uuid=True), sa.ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW_DEFAULT),
    )
    op.create_index(
        "uq_active_threshold_crop_variable",
        "threshold_rules",
        ["crop_id", "variable"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_index(
        "uq_pending_alert_sensor_variable",
        "alerts",
        ["sensor_id", "variable"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index("ix_sensors_crop", "sensors", ["crop_id"])
    op.create_index("ix_devices_last_seen", "devices", ["last_seen_at"])
    op.create_index("ix_alerts_active", "alerts", ["status", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_alerts_active", table_name="alerts")
    op.drop_index("ix_devices_last_seen", table_name="devices")
    op.drop_index("ix_sensors_crop", table_name="sensors")
    op.drop_index("uq_pending_alert_sensor_variable", table_name="alerts")
    op.drop_index("uq_active_threshold_crop_variable", table_name="threshold_rules")
    op.drop_table("alert_notifications")
    op.drop_table("alerts")
    op.drop_table("threshold_rules")
    op.drop_table("sensors")
    op.drop_table("devices")
    op.drop_table("user_crops")
    op.drop_table("crops")
    op.drop_table("installations")
    op.drop_table("password_recoveries")
    op.drop_table("user_sessions")
    op.drop_table("role_permissions")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
    op.drop_table("permissions")
    op.drop_table("roles")
