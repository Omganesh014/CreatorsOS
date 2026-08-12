"""prompt_version and model lineage on agent_results

Records which prompt version (and, when real mode runs, which model) produced
each artifact, so output regressions can be traced back to the exact prompt
lineage. Defaults keep legacy rows readable.

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-12

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agent_results") as batch_op:
        batch_op.add_column(
            sa.Column(
                "prompt_version",
                sa.String(length=16),
                nullable=False,
                server_default="1.0",
            )
        )
        batch_op.add_column(
            sa.Column("model", sa.String(length=64), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_results") as batch_op:
        batch_op.drop_column("model")
        batch_op.drop_column("prompt_version")
