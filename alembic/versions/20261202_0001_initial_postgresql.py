"""Initial PostgreSQL ticket and event schema."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261202_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

category = postgresql.ENUM(
    "duvida", "reclamacao", "solicitacao", "elogio", "outro",
    name="ticket_category", create_type=False,
)
priority = postgresql.ENUM(
    "baixa", "media", "alta", "critica", name="ticket_priority", create_type=False
)
department = postgresql.ENUM(
    "financeiro", "logistica", "suporte", "comercial", "atendimento", "outro",
    name="ticket_department", create_type=False,
)
status = postgresql.ENUM(
    "novo", "em_atendimento", "resolvido", "cancelado",
    name="ticket_status", create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    category.create(bind, checkfirst=True)
    priority.create(bind, checkfirst=True)
    department.create(bind, checkfirst=True)
    status.create(bind, checkfirst=True)

    op.create_table(
        "tickets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("customer_name", sa.String(length=120), nullable=False),
        sa.Column("customer_email", sa.String(length=254), nullable=False),
        sa.Column("original_message", sa.String(length=5000), nullable=False),
        sa.Column("category", category, nullable=False),
        sa.Column("priority", priority, nullable=False),
        sa.Column("department", department, nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("suggested_reply", sa.String(length=2000), nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tickets"),
        sa.UniqueConstraint("idempotency_key", name="uq_tickets_idempotency_key"),
    )
    op.create_index("ix_tickets_category", "tickets", ["category"], unique=False)
    op.create_index("ix_tickets_priority", "tickets", ["priority"], unique=False)
    op.create_index("ix_tickets_department", "tickets", ["department"], unique=False)
    op.create_index("ix_tickets_status", "tickets", ["status"], unique=False)
    op.create_index("ix_tickets_created_at_id", "tickets", ["created_at", "id"], unique=False)

    op.create_table(
        "events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("previous_value", sa.String(length=500), nullable=True),
        sa.Column("new_value", sa.String(length=500), nullable=True),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["tickets.id"], name="fk_events_ticket_id_tickets", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("event_id", name="pk_events"),
    )
    op.create_index(
        "ix_events_ticket_created", "events", ["ticket_id", "created_at", "event_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_events_ticket_created", table_name="events")
    op.drop_table("events")
    op.drop_index("ix_tickets_created_at_id", table_name="tickets")
    op.drop_index("ix_tickets_status", table_name="tickets")
    op.drop_index("ix_tickets_department", table_name="tickets")
    op.drop_index("ix_tickets_priority", table_name="tickets")
    op.drop_index("ix_tickets_category", table_name="tickets")
    op.drop_table("tickets")
    status.drop(op.get_bind(), checkfirst=True)
    department.drop(op.get_bind(), checkfirst=True)
    priority.drop(op.get_bind(), checkfirst=True)
    category.drop(op.get_bind(), checkfirst=True)
