"""PostgreSQL evidence retrieval index."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE evidence_chunks (
            evidence_id varchar(36) REFERENCES evidence(id) ON DELETE CASCADE,
            ordinal integer NOT NULL,
            body text NOT NULL,
            embedding vector(384) NOT NULL,
            model varchar(128) NOT NULL,
            document tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
            PRIMARY KEY (evidence_id, ordinal, model)
        )
    """)
    op.execute("CREATE INDEX evidence_chunks_document_idx ON evidence_chunks USING gin (document)")


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP TABLE evidence_chunks")
