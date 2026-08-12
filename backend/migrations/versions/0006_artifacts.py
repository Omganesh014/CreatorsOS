"""add artifact_url to agent_results

Render-stage agents (tts/footage/render) persist the URL of the artifact
they produced (audio track, scene clips, final MP4) so the UI can play or
download it directly from run details.

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-12

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agent_results") as batch_op:
        batch_op.add_column(
            sa.Column("artifact_url", sa.String(length=512), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_results") as batch_op:
        batch_op.drop_column("artifact_url")