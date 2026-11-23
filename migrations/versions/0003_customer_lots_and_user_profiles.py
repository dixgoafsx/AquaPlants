"""Add production details, customer lot allocations, and editable user profiles."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0003_customer_lots_profiles"
down_revision = "0002_client_roles_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("name", sa.String(length=120), nullable=False, server_default="Usuario"),
    )
    op.add_column(
        "crops",
        sa.Column("production_phase", sa.String(length=32), nullable=False, server_default="germination"),
    )
    op.add_column(
        "crops",
        sa.Column("available_quantity", sa.Numeric(12, 3), nullable=False, server_default="0"),
    )
    op.add_column(
        "crops",
        sa.Column("quantity_unit", sa.String(length=16), nullable=False, server_default="kg"),
    )
    op.add_column(
        "crops",
        sa.Column("health_status", sa.String(length=16), nullable=False, server_default="good"),
    )
    op.add_column("crops", sa.Column("estimated_availability", sa.Date(), nullable=True))
    op.create_check_constraint(
        "ck_crops_production_phase",
        "crops",
        "production_phase IN ('germination', 'growing', 'ready_for_harvest', 'packed', 'in_transit', 'delivered')",
    )
    op.create_check_constraint("ck_crops_available_quantity", "crops", "available_quantity >= 0")
    op.create_check_constraint(
        "ck_crops_health_status",
        "crops",
        "health_status IN ('good', 'warning', 'critical')",
    )

    op.alter_column(
        "customer_orders",
        "quantity",
        existing_type=sa.Integer(),
        type_=sa.Numeric(12, 3),
        postgresql_using="quantity::numeric(12,3)",
    )
    op.add_column(
        "customer_orders",
        sa.Column("quantity_unit", sa.String(length=16), nullable=False, server_default="kg"),
    )
    op.create_table(
        "customer_allocations",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("crop_id", UUID(as_uuid=True), sa.ForeignKey("crops.id"), nullable=False),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("customer_orders.id", ondelete="SET NULL")),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="reserved"),
        sa.Column("estimated_delivery", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="ck_customer_allocations_quantity"),
        sa.CheckConstraint(
            "status IN ('reserved', 'preparing', 'shipped', 'delivered', 'cancelled')",
            name="ck_customer_allocations_status",
        ),
    )
    op.create_index("ix_customer_allocations_owner", "customer_allocations", ["customer_id"])
    op.create_index("ix_customer_allocations_crop", "customer_allocations", ["crop_id"])


def downgrade() -> None:
    op.drop_index("ix_customer_allocations_crop", table_name="customer_allocations")
    op.drop_index("ix_customer_allocations_owner", table_name="customer_allocations")
    op.drop_table("customer_allocations")
    op.drop_column("customer_orders", "quantity_unit")
    op.alter_column(
        "customer_orders",
        "quantity",
        existing_type=sa.Numeric(12, 3),
        type_=sa.Integer(),
        postgresql_using="quantity::integer",
    )
    op.drop_constraint("ck_crops_health_status", "crops", type_="check")
    op.drop_constraint("ck_crops_available_quantity", "crops", type_="check")
    op.drop_constraint("ck_crops_production_phase", "crops", type_="check")
    op.drop_column("crops", "estimated_availability")
    op.drop_column("crops", "health_status")
    op.drop_column("crops", "quantity_unit")
    op.drop_column("crops", "available_quantity")
    op.drop_column("crops", "production_phase")
    op.drop_column("users", "name")
