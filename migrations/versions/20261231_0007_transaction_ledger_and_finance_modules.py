"""transaction ledger and finance modules

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


CLASSES = ("crypto", "forex", "stock", "etf", "index", "commodity", "future")
NEW_CLASSES = ("fund", "bond", "government", "other")
GUARD = """
CREATE FUNCTION wanger_transactions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' AND current_setting('wanger.allow_purge', true) = 'on' THEN
    RETURN OLD;
  END IF;
  -- The only change ever allowed: marking a live row as void.
  IF TG_OP = 'UPDATE' AND OLD.voided_at IS NULL AND NEW.voided_at IS NOT NULL
     AND to_jsonb(NEW) - 'voided_at' - 'void_reason' = to_jsonb(OLD) - 'voided_at' - 'void_reason' THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'transactions are append-only' USING ERRCODE = 'restrict_violation';
END $$
"""


def refuse_if(query: str, message: str) -> None:
    if not op.get_context().as_sql and op.get_bind().scalar(sa.text(f"SELECT EXISTS ({query})")):
        raise RuntimeError(message)


def upgrade() -> None:
    # Typed-in holdings have no dates, purchases or exchange rates, so they cannot become transactions without guessing.
    refuse_if(
        "SELECT 1 FROM portfolio_positions UNION ALL SELECT 1 FROM portfolios WHERE cash <> 0",
        "this database has portfolios in the old form: export them, remove their holdings and cash, then migrate and "
        "enter or import the transactions",
    )
    op.create_table('company_facts',
    sa.Column('cik', sa.String(length=10), nullable=False),
    sa.Column('item', sa.String(length=40), nullable=False),
    sa.Column('concept', sa.String(length=120), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=True),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('value', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('form', sa.String(length=12), nullable=False),
    sa.Column('fiscal_year', sa.Integer(), nullable=True),
    sa.Column('fiscal_period', sa.String(length=4), nullable=True),
    sa.Column('filed_on', sa.Date(), nullable=False),
    sa.Column('accession', sa.String(length=25), nullable=False),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_company_facts')),
    sa.UniqueConstraint('cik', 'item', 'unit', 'starts_on', 'ends_on', name=op.f('uq_company_facts_cik_item_unit_starts_on_ends_on'), postgresql_nulls_not_distinct=True)
    )
    op.create_index('ix_company_facts_cik_item', 'company_facts', ['cik', 'item'], unique=False)
    op.create_table('dashboards',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_dashboards_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dashboards')),
    sa.UniqueConstraint('user_id', 'name', name=op.f('uq_dashboards_user_id_name'))
    )
    op.create_index(op.f('ix_dashboards_user_id'), 'dashboards', ['user_id'], unique=False)
    op.create_table('economic_events',
    sa.Column('source_id', sa.String(length=30), nullable=False),
    sa.Column('uid', sa.String(length=200), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('category', sa.String(length=30), nullable=False),
    sa.Column('country', sa.String(length=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('time_known', sa.Boolean(), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=True),
    sa.Column('source_ts', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], name=op.f('fk_economic_events_source_id_data_sources')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_economic_events')),
    sa.UniqueConstraint('source_id', 'uid', name=op.f('uq_economic_events_source_id_uid'))
    )
    op.create_index(op.f('ix_economic_events_starts_at'), 'economic_events', ['starts_at'], unique=False)
    op.create_table('news_items',
    sa.Column('source_id', sa.String(length=30), nullable=False),
    sa.Column('publisher', sa.String(length=120), nullable=False),
    sa.Column('url', sa.String(length=700), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('topic', sa.String(length=30), nullable=False),
    sa.Column('country', sa.String(length=2), nullable=False),
    sa.Column('cik', sa.String(length=10), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], name=op.f('fk_news_items_source_id_data_sources')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_news_items')),
    sa.UniqueConstraint('url', name=op.f('uq_news_items_url'))
    )
    op.create_index(op.f('ix_news_items_cik'), 'news_items', ['cik'], unique=False)
    op.create_index(op.f('ix_news_items_published_at'), 'news_items', ['published_at'], unique=False)
    op.create_index(op.f('ix_news_items_topic'), 'news_items', ['topic'], unique=False)
    op.create_table('instrument_identifiers',
    sa.Column('instrument_id', sa.Uuid(), nullable=False),
    sa.Column('scheme', sa.String(length=10), nullable=False),
    sa.Column('value', sa.String(length=40), nullable=False),
    sa.CheckConstraint("scheme IN ('isin', 'cusip', 'figi', 'sedol', 'cik', 'wkn')", name=op.f('ck_instrument_identifiers_scheme')),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name=op.f('fk_instrument_identifiers_instrument_id_instruments'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('instrument_id', 'scheme', name=op.f('pk_instrument_identifiers'))
    )
    op.create_index(op.f('ix_instrument_identifiers_value'), 'instrument_identifiers', ['value'], unique=False)
    op.create_table('manual_prices',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('instrument_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('price', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('entered_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('price > 0', name=op.f('ck_manual_prices_price')),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name=op.f('fk_manual_prices_instrument_id_instruments'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_manual_prices_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'instrument_id', 'day', name=op.f('pk_manual_prices'))
    )
    op.create_table('portfolio_accounts',
    sa.Column('portfolio_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("kind IN ('brokerage','retirement','wallet','bank','other')", name=op.f('ck_portfolio_accounts_kind')),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], name=op.f('fk_portfolio_accounts_portfolio_id_portfolios'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_portfolio_accounts')),
    sa.UniqueConstraint('portfolio_id', 'name', name=op.f('uq_portfolio_accounts_portfolio_id_name'))
    )
    op.create_table('portfolio_alerts',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('portfolio_id', sa.Uuid(), nullable=False),
    sa.Column('instrument_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('threshold', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('cooldown_hours', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('was_true', sa.Boolean(), nullable=False),
    sa.Column('last_value', sa.Numeric(precision=38, scale=18), nullable=True),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_fired_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("kind IN ('value_above','value_below','drawdown_above','weight_above','cash_below')", name=op.f('ck_portfolio_alerts_kind')),
    sa.CheckConstraint("status IN ('active','paused')", name=op.f('ck_portfolio_alerts_status')),
    sa.CheckConstraint('cooldown_hours BETWEEN 1 AND 720', name=op.f('ck_portfolio_alerts_cooldown')),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name=op.f('fk_portfolio_alerts_instrument_id_instruments'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], name=op.f('fk_portfolio_alerts_portfolio_id_portfolios'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_portfolio_alerts_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_portfolio_alerts'))
    )
    op.create_index(op.f('ix_portfolio_alerts_portfolio_id'), 'portfolio_alerts', ['portfolio_id'], unique=False)
    op.create_index(op.f('ix_portfolio_alerts_user_id'), 'portfolio_alerts', ['user_id'], unique=False)
    op.create_table('transaction_import_batches',
    sa.Column('portfolio_id', sa.Uuid(), nullable=False),
    sa.Column('filename', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('content', sa.Text(), nullable=True),
    sa.Column('mapping', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], name=op.f('fk_transaction_import_batches_portfolio_id_portfolios'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_transaction_import_batches'))
    )
    op.create_index(op.f('ix_transaction_import_batches_portfolio_id'), 'transaction_import_batches', ['portfolio_id'], unique=False)
    op.create_table('transactions',
    sa.Column('seq', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('portfolio_id', sa.Uuid(), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('type', sa.String(length=20), nullable=False),
    sa.Column('instrument_id', sa.Uuid(), nullable=True),
    sa.Column('related_instrument_id', sa.Uuid(), nullable=True),
    sa.Column('quantity', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('price', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('amount', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('fees', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('taxes', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('ratio', sa.Numeric(precision=38, scale=18), nullable=True),
    sa.Column('cost_fraction', sa.Numeric(precision=38, scale=18), nullable=True),
    sa.Column('currency', sa.String(length=10), nullable=False),
    sa.Column('fx_rate', sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column('fx_source', sa.String(length=20), nullable=False),
    sa.Column('fx_as_of', sa.DateTime(timezone=True), nullable=True),
    sa.Column('traded_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('settles_on', sa.Date(), nullable=True),
    sa.Column('notes', sa.String(length=1000), nullable=False),
    sa.Column('external_ref', sa.String(length=80), nullable=True),
    sa.Column('source', sa.String(length=12), nullable=False),
    sa.Column('client_key', sa.Uuid(), nullable=True),
    sa.Column('import_batch_id', sa.Uuid(), nullable=True),
    sa.Column('import_key', sa.String(length=64), nullable=True),
    sa.Column('replaces_id', sa.Uuid(), nullable=True),
    sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('void_reason', sa.String(length=200), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("type IN ('deposit', 'transfer_in', 'cash_adjustment', 'split', 'stock_dividend', 'merger', 'spin_off', 'buy', 'dividend', 'interest', 'fee', 'tax', 'sell', 'transfer_out', 'withdrawal')", name=op.f('ck_transactions_type')),
    sa.CheckConstraint('(voided_at IS NULL) = (void_reason IS NULL)', name=op.f('ck_transactions_void')),
    sa.CheckConstraint('quantity >= 0 AND price >= 0 AND fees >= 0 AND taxes >= 0 AND fx_rate > 0', name=op.f('ck_transactions_signs')),
    sa.ForeignKeyConstraint(['account_id'], ['portfolio_accounts.id'], name=op.f('fk_transactions_account_id_portfolio_accounts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['transaction_import_batches.id'], name=op.f('fk_transactions_import_batch_id_transaction_import_batches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name=op.f('fk_transactions_instrument_id_instruments')),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], name=op.f('fk_transactions_portfolio_id_portfolios'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['related_instrument_id'], ['instruments.id'], name=op.f('fk_transactions_related_instrument_id_instruments')),
    sa.ForeignKeyConstraint(['replaces_id'], ['transactions.id'], name=op.f('fk_transactions_replaces_id_transactions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_transactions')),
    sa.UniqueConstraint('seq', name=op.f('uq_transactions_seq'))
    )
    op.create_index(op.f('ix_transactions_account_id'), 'transactions', ['account_id'], unique=False)
    op.create_index(op.f('ix_transactions_import_batch_id'), 'transactions', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_transactions_instrument_id'), 'transactions', ['instrument_id'], unique=False)
    op.create_index('ix_transactions_portfolio_id_traded_at', 'transactions', ['portfolio_id', 'traded_at'], unique=False)
    op.create_index('uq_transactions_client_key', 'transactions', ['portfolio_id', 'client_key'], unique=True, postgresql_where=sa.text('client_key IS NOT NULL'))
    op.create_index('uq_transactions_import_key', 'transactions', ['portfolio_id', 'import_key'], unique=True, postgresql_where=sa.text('import_key IS NOT NULL AND voided_at IS NULL'))
    op.drop_table('portfolio_positions')
    op.add_column('instruments', sa.Column('country', sa.String(length=2), nullable=True))
    op.add_column('instruments', sa.Column('sector', sa.String(length=60), nullable=True))
    op.add_column('instruments', sa.Column('industry', sa.String(length=120), nullable=True))
    op.add_column('portfolio_valuations', sa.Column('method', sa.String(length=20), server_default=sa.text("''"), nullable=False))
    op.alter_column('portfolio_valuations', 'method', server_default=None)
    op.add_column('portfolio_valuations', sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('portfolios', sa.Column('description', sa.String(length=500), server_default=sa.text("''"), nullable=False))
    op.alter_column('portfolios', 'description', server_default=None)
    op.add_column('portfolios', sa.Column('cost_basis', sa.String(length=10), server_default=sa.text("'fifo'"), nullable=False))
    op.alter_column('portfolios', 'cost_basis', server_default=None)
    op.add_column('portfolios', sa.Column('track_cash', sa.Boolean(), server_default=sa.text("true"), nullable=False))
    op.alter_column('portfolios', 'track_cash', server_default=None)
    op.add_column('portfolios', sa.Column('status', sa.String(length=10), server_default=sa.text("'active'"), nullable=False))
    op.alter_column('portfolios', 'status', server_default=None)
    op.add_column('portfolios', sa.Column('benchmark_id', sa.Uuid(), nullable=True))
    op.add_column('portfolios', sa.Column('tags', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False))
    op.alter_column('portfolios', 'tags', server_default=None)
    op.add_column('portfolios', sa.Column('revision', sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.alter_column('portfolios', 'revision', server_default=None)
    op.add_column('portfolios', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False))
    op.create_foreign_key(op.f('fk_portfolios_benchmark_id_instruments'), 'portfolios', 'instruments', ['benchmark_id'], ['id'], ondelete='SET NULL')
    op.drop_column('portfolios', 'cash')
    op.add_column('users', sa.Column('role', sa.String(length=10), server_default=sa.text("'user'"), nullable=False))
    op.alter_column('users', 'role', server_default=None)
    op.add_column('users', sa.Column('ai_portfolio_consent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('quiet_from', sa.Integer(), nullable=True))
    op.add_column('users', sa.Column('quiet_to', sa.Integer(), nullable=True))

    op.create_check_constraint("cost_basis", "portfolios", "cost_basis IN ('fifo', 'average')")
    op.create_check_constraint("status", "portfolios", "status IN ('active','archived')")
    op.drop_constraint("asset_class", "instruments", type_="check")
    op.create_check_constraint("asset_class", "instruments", f"asset_class IN {CLASSES + NEW_CLASSES}")
    op.execute("UPDATE entitlements SET plan = 'investor' WHERE plan = 'student'")
    op.execute("UPDATE entitlements SET plan = 'advanced' WHERE plan = 'professional'")
    op.execute(
        "INSERT INTO portfolio_accounts (id, portfolio_id, name, kind) "
        "SELECT gen_random_uuid(), id, 'Main', 'brokerage' FROM portfolios"
    )
    op.execute(GUARD)
    op.execute(
        "CREATE TRIGGER transactions_guard BEFORE UPDATE OR DELETE ON transactions "
        "FOR EACH ROW EXECUTE FUNCTION wanger_transactions_guard()"
    )
    op.execute(
        "CREATE TRIGGER transactions_no_truncate BEFORE TRUNCATE ON transactions "
        "FOR EACH STATEMENT EXECUTE FUNCTION wanger_transactions_guard()"
    )


def downgrade() -> None:
    refuse_if("SELECT 1 FROM transactions", "going back would delete recorded transactions")
    op.execute("UPDATE entitlements SET plan = 'student' WHERE plan = 'investor'")
    op.execute("UPDATE entitlements SET plan = 'professional' WHERE plan IN ('pro', 'advanced')")
    op.drop_constraint("asset_class", "instruments", type_="check")
    op.create_check_constraint("asset_class", "instruments", f"asset_class IN {CLASSES}")
    op.drop_constraint("status", "portfolios", type_="check")
    op.drop_constraint("cost_basis", "portfolios", type_="check")
    op.drop_column('users', 'quiet_to')
    op.drop_column('users', 'quiet_from')
    op.drop_column('users', 'ai_portfolio_consent_at')
    op.drop_column('users', 'role')
    op.add_column('portfolios', sa.Column('cash', sa.NUMERIC(precision=38, scale=18), server_default=sa.text("0"), nullable=False))
    op.alter_column('portfolios', 'cash', server_default=None)
    op.drop_constraint(op.f('fk_portfolios_benchmark_id_instruments'), 'portfolios', type_='foreignkey')
    op.drop_column('portfolios', 'updated_at')
    op.drop_column('portfolios', 'revision')
    op.drop_column('portfolios', 'tags')
    op.drop_column('portfolios', 'benchmark_id')
    op.drop_column('portfolios', 'status')
    op.drop_column('portfolios', 'track_cash')
    op.drop_column('portfolios', 'cost_basis')
    op.drop_column('portfolios', 'description')
    op.drop_column('portfolio_valuations', 'recorded_at')
    op.drop_column('portfolio_valuations', 'method')
    op.drop_column('instruments', 'industry')
    op.drop_column('instruments', 'sector')
    op.drop_column('instruments', 'country')
    op.create_table('portfolio_positions',
    sa.Column('portfolio_id', sa.UUID(), autoincrement=False, nullable=False),
    sa.Column('instrument_id', sa.UUID(), autoincrement=False, nullable=False),
    sa.Column('quantity', sa.NUMERIC(precision=38, scale=18), autoincrement=False, nullable=False),
    sa.Column('average_price', sa.NUMERIC(precision=38, scale=18), autoincrement=False, nullable=False),
    sa.Column('manual_price', sa.NUMERIC(precision=38, scale=18), autoincrement=False, nullable=True),
    sa.Column('manual_price_at', postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True),
    sa.Column('id', sa.UUID(), autoincrement=False, nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('clock_timestamp()'), autoincrement=False, nullable=False),
    sa.Column('updated_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('clock_timestamp()'), autoincrement=False, nullable=False),
    sa.CheckConstraint('quantity <> 0::numeric AND average_price > 0::numeric', name=op.f('ck_portfolio_positions_values')),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name=op.f('fk_portfolio_positions_instrument_id_instruments')),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], name=op.f('fk_portfolio_positions_portfolio_id_portfolios'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_portfolio_positions')),
    sa.UniqueConstraint('portfolio_id', 'instrument_id', name=op.f('uq_portfolio_positions_portfolio_id_instrument_id'), postgresql_include=[], postgresql_nulls_not_distinct=False)
    )
    op.drop_index('uq_transactions_import_key', table_name='transactions', postgresql_where=sa.text('import_key IS NOT NULL AND voided_at IS NULL'))
    op.drop_index('uq_transactions_client_key', table_name='transactions', postgresql_where=sa.text('client_key IS NOT NULL'))
    op.drop_index('ix_transactions_portfolio_id_traded_at', table_name='transactions')
    op.drop_index(op.f('ix_transactions_instrument_id'), table_name='transactions')
    op.drop_index(op.f('ix_transactions_import_batch_id'), table_name='transactions')
    op.drop_index(op.f('ix_transactions_account_id'), table_name='transactions')
    op.drop_table('transactions')
    op.execute("DROP FUNCTION wanger_transactions_guard()")
    op.drop_index(op.f('ix_transaction_import_batches_portfolio_id'), table_name='transaction_import_batches')
    op.drop_table('transaction_import_batches')
    op.drop_index(op.f('ix_portfolio_alerts_user_id'), table_name='portfolio_alerts')
    op.drop_index(op.f('ix_portfolio_alerts_portfolio_id'), table_name='portfolio_alerts')
    op.drop_table('portfolio_alerts')
    op.drop_table('portfolio_accounts')
    op.drop_table('manual_prices')
    op.drop_index(op.f('ix_instrument_identifiers_value'), table_name='instrument_identifiers')
    op.drop_table('instrument_identifiers')
    op.drop_index(op.f('ix_news_items_topic'), table_name='news_items')
    op.drop_index(op.f('ix_news_items_published_at'), table_name='news_items')
    op.drop_index(op.f('ix_news_items_cik'), table_name='news_items')
    op.drop_table('news_items')
    op.drop_index(op.f('ix_economic_events_starts_at'), table_name='economic_events')
    op.drop_table('economic_events')
    op.drop_index(op.f('ix_dashboards_user_id'), table_name='dashboards')
    op.drop_table('dashboards')
    op.drop_index('ix_company_facts_cik_item', table_name='company_facts')
    op.drop_table('company_facts')
