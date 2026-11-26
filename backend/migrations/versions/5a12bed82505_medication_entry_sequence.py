from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5a12bed82505'
down_revision: Union[str, Sequence[str], None] = 'eb9f65e5b054'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('medications', sa.Column('seq', sa.BigInteger(), sa.Identity(always=False), nullable=False))
    op.create_unique_constraint('medications_seq_key', 'medications', ['seq'])


def downgrade() -> None:
    op.drop_constraint('medications_seq_key', 'medications', type_='unique')
    op.drop_column('medications', 'seq')
