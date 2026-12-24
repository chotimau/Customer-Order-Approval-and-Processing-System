"""phase 5 structured rejection reason

Revision ID: 5e1b2c3d4f60
Revises: c8731cbd6c55
Create Date: 2026-12-24 12:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '5e1b2c3d4f60'
down_revision = 'c8731cbd6c55'
branch_labels = None
depends_on = None


def upgrade():
    # Add a structured rejection category and keep the existing free-text
    # reason column as the separate explanation column. Existing values are
    # preserved by renaming the column.
    with op.batch_alter_table('approval_decisions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reason_category', sa.Text(), nullable=True))
        batch_op.alter_column(
            'reason',
            new_column_name='reason_explanation',
            existing_type=sa.Text(),
            existing_nullable=True,
        )


def downgrade():
    with op.batch_alter_table('approval_decisions', schema=None) as batch_op:
        batch_op.alter_column(
            'reason_explanation',
            new_column_name='reason',
            existing_type=sa.Text(),
            existing_nullable=True,
        )
        batch_op.drop_column('reason_category')
