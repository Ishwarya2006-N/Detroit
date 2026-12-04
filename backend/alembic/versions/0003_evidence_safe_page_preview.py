"""evidence_safe_page_preview

Revision ID: 0003_evidence_safe_page_preview
Revises: 0002_clinical_evidence_graph
Create Date: 2026-12-02 21:40:00.000000

Additive-only migration adding nullable safe_pages_json column to
clinical_evidence_documents for read-only source document inspection.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0003_evidence_safe_page_preview"
down_revision: Union[str, Sequence[str], None] = "0002_clinical_evidence_graph"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable safe_pages_json column to clinical_evidence_documents."""
    op.add_column(
        "clinical_evidence_documents",
        sa.Column("safe_pages_json", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    """Remove safe_pages_json column from clinical_evidence_documents."""
    op.drop_column("clinical_evidence_documents", "safe_pages_json")
