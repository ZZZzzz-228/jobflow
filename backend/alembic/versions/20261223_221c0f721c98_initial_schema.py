"""initial schema

Revision ID: 221c0f721c98
Revises: 
Create Date: 2026-12-23 12:22:12.068229

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql

import app.db.types  # noqa: F401  (custom UTCDateTime column type used by columns below)
from alembic import op

revision: str = '221c0f721c98'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('collector_state',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('instance_id', sa.String(length=80), nullable=True),
    sa.Column('worker_mode', sa.String(length=16), nullable=True),
    sa.Column('telegram_user_id', sa.BigInteger(), nullable=True),
    sa.Column('telegram_username', sa.String(length=120), nullable=True),
    sa.Column('telegram_phone_masked', sa.String(length=32), nullable=True),
    sa.Column('started_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_heartbeat_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_message_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_import_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_error_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('messages_processed', sa.BigInteger(), nullable=False),
    sa.Column('jobs_found', sa.BigInteger(), nullable=False),
    sa.Column('messages_today', sa.BigInteger(), nullable=False),
    sa.Column('today_date', sa.String(length=10), nullable=True),
    sa.Column('active_sources', sa.Integer(), nullable=False),
    sa.Column('queue_size', sa.Integer(), nullable=False),
    sa.Column('stop_requested_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('flood_wait_until', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('auth_state', sa.String(length=24), nullable=False),
    sa.Column('auth_phone', sa.String(length=32), nullable=True),
    sa.Column('auth_error', sa.Text(), nullable=True),
    sa.Column('last_reconnect_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_collector_state'))
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('username', sa.String(length=80), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('last_login_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('deleted_at', app.db.types.UTCDateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users'))
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)

    op.create_table('keyword_groups',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('match_mode', sa.String(length=8), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('case_sensitive', sa.Boolean(), nullable=False),
    sa.Column('whole_word', sa.Boolean(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_keyword_groups_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_keyword_groups')),
    sa.UniqueConstraint('user_id', 'name', name='uq_keyword_groups_user_id_name')
    )
    op.create_table('search_queries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('query', sa.String(length=200), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('last_run_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_status', sa.String(length=32), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('results_count', sa.Integer(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_search_queries_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_search_queries')),
    sa.UniqueConstraint('user_id', 'query', name='uq_search_queries_user_id_query')
    )
    with op.batch_alter_table('search_queries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_search_queries_user_id'), ['user_id'], unique=False)

    op.create_table('sources',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('telegram_chat_id', sa.BigInteger(), nullable=True),
    sa.Column('username', sa.String(length=120), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=True),
    sa.Column('source_type', sa.String(length=20), nullable=False),
    sa.Column('link', sa.String(length=500), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('initial_import_days', sa.Integer(), nullable=False),
    sa.Column('last_message_id', sa.BigInteger(), nullable=True),
    sa.Column('last_message_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_import_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_checked_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('messages_total', sa.Integer(), nullable=False),
    sa.Column('jobs_total', sa.Integer(), nullable=False),
    sa.Column('history_loaded', sa.Boolean(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('deleted_at', app.db.types.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_sources_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sources')),
    sa.UniqueConstraint('user_id', 'telegram_chat_id', name='uq_sources_user_id_telegram_chat_id'),
    sa.UniqueConstraint('user_id', 'username', name='uq_sources_user_id_username')
    )
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sources_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_sources_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_sources_user_id_status', ['user_id', 'status'], unique=False)

    op.create_table('telegram_auth_flows',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('flow_id', sa.String(length=64), nullable=False),
    sa.Column('phone_masked', sa.String(length=32), nullable=True),
    sa.Column('phone_code_hash_encrypted', sa.Text(), nullable=True),
    sa.Column('session_file', sa.String(length=255), nullable=True),
    sa.Column('stage', sa.String(length=24), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('expires_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('completed_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_telegram_auth_flows_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_telegram_auth_flows'))
    )
    with op.batch_alter_table('telegram_auth_flows', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_telegram_auth_flows_flow_id'), ['flow_id'], unique=True)

    op.create_table('telegram_credentials',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('api_id', sa.Integer(), nullable=True),
    sa.Column('api_hash_encrypted', sa.Text(), nullable=True),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('session_name', sa.String(length=80), nullable=False),
    sa.Column('is_authorized', sa.Boolean(), nullable=False),
    sa.Column('telegram_user_id', sa.Integer(), nullable=True),
    sa.Column('telegram_username', sa.String(length=120), nullable=True),
    sa.Column('authorized_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_validated_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_telegram_credentials_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_telegram_credentials'))
    )
    op.create_table('user_settings',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('locale', sa.String(length=10), nullable=False),
    sa.Column('theme', sa.String(length=16), nullable=False),
    sa.Column('default_currency', sa.String(length=8), nullable=False),
    sa.Column('notifications_enabled', sa.Boolean(), nullable=False),
    sa.Column('min_relevance_score', sa.Float(), nullable=False),
    sa.Column('jobs_page_size', sa.Integer(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_settings_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_user_settings'))
    )
    op.create_table('keywords',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('group_id', sa.Integer(), nullable=True),
    sa.Column('value', sa.String(length=160), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('synonyms', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('language', sa.String(length=8), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('weight', sa.Float(), nullable=False),
    sa.Column('matches_count', sa.Integer(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['group_id'], ['keyword_groups.id'], name=op.f('fk_keywords_group_id_keyword_groups'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_keywords_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_keywords')),
    sa.UniqueConstraint('user_id', 'group_id', 'kind', 'value', name='uq_keywords_user_group_kind_value')
    )
    with op.batch_alter_table('keywords', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_keywords_group_id'), ['group_id'], unique=False)
        batch_op.create_index('ix_keywords_user_id_is_active', ['user_id', 'is_active'], unique=False)

    op.create_table('messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('source_id', sa.Integer(), nullable=True),
    sa.Column('telegram_chat_id', sa.BigInteger(), nullable=False),
    sa.Column('telegram_message_id', sa.BigInteger(), nullable=False),
    sa.Column('sender_id', sa.BigInteger(), nullable=True),
    sa.Column('sender_username', sa.String(length=120), nullable=True),
    sa.Column('text', sa.Text(), nullable=True),
    sa.Column('text_hash', sa.String(length=64), nullable=True),
    sa.Column('normalized_text', sa.Text(), nullable=True),
    sa.Column('message_url', sa.String(length=500), nullable=True),
    sa.Column('published_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('edited_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('is_processed', sa.Boolean(), nullable=False),
    sa.Column('is_matched', sa.Boolean(), nullable=True),
    sa.Column('processed_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('raw', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('relevance_score', sa.Float(), nullable=True),
    sa.Column('matched_keywords', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('is_history', sa.Boolean(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_messages_source_id_sources'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages')),
    sa.UniqueConstraint('telegram_chat_id', 'telegram_message_id', name='uq_messages_chat_message')
    )
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_messages_is_processed'), ['is_processed'], unique=False)
        batch_op.create_index('ix_messages_processed', ['is_processed', 'published_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_messages_published_at'), ['published_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_messages_source_id'), ['source_id'], unique=False)
        batch_op.create_index('ix_messages_source_id_published_at', ['source_id', 'published_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_messages_text_hash'), ['text_hash'], unique=False)

    op.create_table('source_candidates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('search_query_id', sa.Integer(), nullable=True),
    sa.Column('username', sa.String(length=120), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=True),
    sa.Column('link', sa.String(length=500), nullable=True),
    sa.Column('community_type', sa.String(length=20), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('inferred_topic', sa.String(length=160), nullable=True),
    sa.Column('matched_query', sa.String(length=200), nullable=True),
    sa.Column('origin', sa.String(length=24), nullable=False),
    sa.Column('origin_url', sa.String(length=1000), nullable=True),
    sa.Column('participants_count', sa.Integer(), nullable=True),
    sa.Column('telegram_chat_id', sa.BigInteger(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('validation_error', sa.Text(), nullable=True),
    sa.Column('discovered_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('last_checked_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('extra', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['search_query_id'], ['search_queries.id'], name=op.f('fk_source_candidates_search_query_id_search_queries'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_source_candidates_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_candidates')),
    sa.UniqueConstraint('user_id', 'username', name='uq_source_candidates_user_id_username')
    )
    with op.batch_alter_table('source_candidates', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_source_candidates_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_source_candidates_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_source_candidates_user_id_status', ['user_id', 'status'], unique=False)

    op.create_table('jobs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=True),
    sa.Column('profession', sa.String(length=120), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('salary_min', sa.Float(), nullable=True),
    sa.Column('salary_max', sa.Float(), nullable=True),
    sa.Column('salary_currency', sa.String(length=8), nullable=True),
    sa.Column('salary_raw', sa.String(length=255), nullable=True),
    sa.Column('salary_period', sa.String(length=16), nullable=True),
    sa.Column('salary_axis_usd', sa.Float(), nullable=True),
    sa.Column('employment_type', sa.String(length=32), nullable=True),
    sa.Column('work_format', sa.String(length=32), nullable=True),
    sa.Column('location', sa.String(length=160), nullable=True),
    sa.Column('experience', sa.String(length=80), nullable=True),
    sa.Column('skills', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('contact', sa.String(length=500), nullable=True),
    sa.Column('telegram_username', sa.String(length=120), nullable=True),
    sa.Column('published_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('discovered_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('source_id', sa.Integer(), nullable=True),
    sa.Column('primary_message_id', sa.Integer(), nullable=True),
    sa.Column('primary_publication_id', sa.Integer(), nullable=True),
    sa.Column('original_url', sa.String(length=500), nullable=True),
    sa.Column('original_text', sa.Text(), nullable=True),
    sa.Column('normalized_text_hash', sa.String(length=64), nullable=True),
    sa.Column('matched_keywords', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('is_favorite', sa.Boolean(), nullable=False),
    sa.Column('relevance_score', sa.Float(), nullable=False),
    sa.Column('duplicates_count', sa.Integer(), nullable=False),
    sa.Column('is_duplicate', sa.Boolean(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('deleted_at', app.db.types.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['primary_message_id'], ['messages.id'], name=op.f('fk_jobs_primary_message_id_messages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['primary_publication_id'], ['job_sources.id'], name='fk_jobs_primary_publication', ondelete='SET NULL', use_alter=True),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_jobs_source_id_sources'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_jobs_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_jobs'))
    )
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_jobs_discovered_at'), ['discovered_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_is_favorite'), ['is_favorite'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_primary_message_id'), ['primary_message_id'], unique=False)
        batch_op.create_index('ix_jobs_profession', ['profession'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_published_at'), ['published_at'], unique=False)
        batch_op.create_index('ix_jobs_salary_axis', ['salary_axis_usd'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_source_id'), ['source_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_jobs_status'), ['status'], unique=False)
        batch_op.create_index('ix_jobs_status_published_at', ['status', 'published_at'], unique=False)
        batch_op.create_index('ix_jobs_text_hash', ['normalized_text_hash'], unique=False)
        batch_op.create_index('ix_jobs_user_id_deleted_at_published_at', ['user_id', 'deleted_at', 'published_at'], unique=False)

    op.create_table('favorites',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_favorites_job_id_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_favorites_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_favorites')),
    sa.UniqueConstraint('user_id', 'job_id', name='uq_favorites_user_id_job_id')
    )
    op.create_table('job_sources',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('message_id', sa.Integer(), nullable=True),
    sa.Column('source_id', sa.Integer(), nullable=True),
    sa.Column('telegram_chat_id', sa.BigInteger(), nullable=True),
    sa.Column('telegram_message_id', sa.BigInteger(), nullable=True),
    sa.Column('source_username', sa.String(length=120), nullable=True),
    sa.Column('source_title', sa.String(length=255), nullable=True),
    sa.Column('message_url', sa.String(length=500), nullable=True),
    sa.Column('published_at', app.db.types.UTCDateTime(), nullable=True),
    sa.Column('original_text', sa.Text(), nullable=True),
    sa.Column('is_primary', sa.Boolean(), nullable=False),
    sa.Column('similarity', sa.Float(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_job_sources_job_id_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['message_id'], ['messages.id'], name=op.f('fk_job_sources_message_id_messages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_job_sources_source_id_sources'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_sources')),
    sa.UniqueConstraint('message_id', name='uq_job_sources_message_id')
    )
    with op.batch_alter_table('job_sources', schema=None) as batch_op:
        batch_op.create_index('ix_job_sources_chat_message', ['telegram_chat_id', 'telegram_message_id'], unique=False)
        batch_op.create_index('ix_job_sources_job_id', ['job_id'], unique=False)

    op.create_table('parser_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('component', sa.String(length=40), nullable=False),
    sa.Column('level', sa.String(length=16), nullable=False),
    sa.Column('event', sa.String(length=80), nullable=False),
    sa.Column('message_id', sa.Integer(), nullable=True),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('source_id', sa.Integer(), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('details', sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), 'postgresql'), nullable=True),
    sa.Column('duration_ms', sa.Float(), nullable=True),
    sa.Column('created_at', app.db.types.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], name=op.f('fk_parser_logs_job_id_jobs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['message_id'], ['messages.id'], name=op.f('fk_parser_logs_message_id_messages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_parser_logs_source_id_sources'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_parser_logs'))
    )
    with op.batch_alter_table('parser_logs', schema=None) as batch_op:
        batch_op.create_index('ix_parser_logs_component_level_created_at', ['component', 'level', 'created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_parser_logs_job_id'), ['job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_parser_logs_message_id'), ['message_id'], unique=False)

    # End of upgrade.


def downgrade() -> None:
    with op.batch_alter_table('parser_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_parser_logs_message_id'))
        batch_op.drop_index(batch_op.f('ix_parser_logs_job_id'))
        batch_op.drop_index('ix_parser_logs_component_level_created_at')

    op.drop_table('parser_logs')
    with op.batch_alter_table('job_sources', schema=None) as batch_op:
        batch_op.drop_index('ix_job_sources_job_id')
        batch_op.drop_index('ix_job_sources_chat_message')

    op.drop_table('job_sources')
    op.drop_table('favorites')
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_index('ix_jobs_user_id_deleted_at_published_at')
        batch_op.drop_index('ix_jobs_text_hash')
        batch_op.drop_index('ix_jobs_status_published_at')
        batch_op.drop_index(batch_op.f('ix_jobs_status'))
        batch_op.drop_index(batch_op.f('ix_jobs_source_id'))
        batch_op.drop_index('ix_jobs_salary_axis')
        batch_op.drop_index(batch_op.f('ix_jobs_published_at'))
        batch_op.drop_index('ix_jobs_profession')
        batch_op.drop_index(batch_op.f('ix_jobs_primary_message_id'))
        batch_op.drop_index(batch_op.f('ix_jobs_is_favorite'))
        batch_op.drop_index(batch_op.f('ix_jobs_discovered_at'))

    op.drop_table('jobs')
    with op.batch_alter_table('source_candidates', schema=None) as batch_op:
        batch_op.drop_index('ix_source_candidates_user_id_status')
        batch_op.drop_index(batch_op.f('ix_source_candidates_user_id'))
        batch_op.drop_index(batch_op.f('ix_source_candidates_status'))

    op.drop_table('source_candidates')
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_messages_text_hash'))
        batch_op.drop_index('ix_messages_source_id_published_at')
        batch_op.drop_index(batch_op.f('ix_messages_source_id'))
        batch_op.drop_index(batch_op.f('ix_messages_published_at'))
        batch_op.drop_index('ix_messages_processed')
        batch_op.drop_index(batch_op.f('ix_messages_is_processed'))

    op.drop_table('messages')
    with op.batch_alter_table('keywords', schema=None) as batch_op:
        batch_op.drop_index('ix_keywords_user_id_is_active')
        batch_op.drop_index(batch_op.f('ix_keywords_group_id'))

    op.drop_table('keywords')
    op.drop_table('user_settings')
    op.drop_table('telegram_credentials')
    with op.batch_alter_table('telegram_auth_flows', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_telegram_auth_flows_flow_id'))

    op.drop_table('telegram_auth_flows')
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.drop_index('ix_sources_user_id_status')
        batch_op.drop_index(batch_op.f('ix_sources_user_id'))
        batch_op.drop_index(batch_op.f('ix_sources_status'))

    op.drop_table('sources')
    with op.batch_alter_table('search_queries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_search_queries_user_id'))

    op.drop_table('search_queries')
    op.drop_table('keyword_groups')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_email'))

    op.drop_table('users')
    op.drop_table('collector_state')
    # End of downgrade.

