"""История сообщений авторов без изменения исходных вопросов."""
from alembic import op

revision = "0019_question_replies"
down_revision = "0018_method_drafts"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    conn.exec_driver_sql("""CREATE TABLE question_reply(
        id TEXT PRIMARY KEY NOT NULL, kind TEXT NOT NULL, edition TEXT NOT NULL,
        target TEXT NOT NULL, recorded TEXT NOT NULL, source TEXT NOT NULL, reply TEXT NOT NULL)""")
    conn.exec_driver_sql("CREATE INDEX reply_target ON question_reply(kind,edition,target)")


def downgrade():
    raise RuntimeError("В базе могут быть ответы авторов.")
