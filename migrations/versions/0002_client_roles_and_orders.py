"""Add customer orders and replace the legacy Encargado role."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0002_client_roles_orders"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
            legacy_id INTEGER;
            client_id INTEGER;
        BEGIN
            SELECT id INTO legacy_id FROM roles WHERE name = 'Encargado';
            SELECT id INTO client_id FROM roles WHERE name = 'Cliente';
            IF legacy_id IS NOT NULL AND client_id IS NULL THEN
                UPDATE roles SET name = 'Cliente' WHERE id = legacy_id;
            ELSIF legacy_id IS NOT NULL AND client_id IS NOT NULL THEN
                UPDATE users SET role_id = client_id WHERE role_id = legacy_id;
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT client_id, permission_id
                FROM role_permissions
                WHERE role_id = legacy_id
                ON CONFLICT DO NOTHING;
                DELETE FROM role_permissions WHERE role_id = legacy_id;
                DELETE FROM roles WHERE id = legacy_id;
            END IF;
        END
        $$;
        """
    )
    op.create_table(
        "customer_orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("product_name", sa.String(length=120), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("delivery_address", sa.String(length=255), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="ck_customer_orders_quantity"),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'shipped', 'delivered', 'cancelled')",
            name="ck_customer_orders_status",
        ),
    )
    op.create_index(
        "ix_customer_orders_owner_created",
        "customer_orders",
        ["customer_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_customer_orders_owner_created", table_name="customer_orders")
    op.drop_table("customer_orders")
    op.execute(
        """
        UPDATE roles SET name = 'Encargado'
        WHERE name = 'Cliente'
          AND NOT EXISTS (SELECT 1 FROM roles WHERE name = 'Encargado');
        """
    )
