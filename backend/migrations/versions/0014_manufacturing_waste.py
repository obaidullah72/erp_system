"""Allow the abnormal_loss classification on material consumption."""
from alembic import op
import sqlalchemy as sa

revision = "0014_manufacturing_waste"
down_revision = "0013_manufacturing"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("material_consumptions", "use", existing_type=sa.String(12), type_=sa.String(16))


def downgrade():
    op.alter_column("material_consumptions", "use", existing_type=sa.String(16), type_=sa.String(12))
