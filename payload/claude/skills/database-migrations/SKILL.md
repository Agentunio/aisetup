---
name: database-migrations
description: Database migration best practices for schema changes, data migrations, rollbacks, and zero-downtime deployments with Laravel (php artisan migrate, Schema builder) and WordPress (dbDelta, versioned plugin upgrades) on MySQL/MariaDB and PostgreSQL. Use this whenever creating or altering tables, adding or removing columns or indexes, backfilling data, writing Laravel migration files, changing a WordPress plugin's database schema, or planning safe production schema changes — even when the user doesn't say the word "migration".
metadata:
  origin: ECC
---

# Database Migration Patterns (Laravel + WordPress / MySQL + PostgreSQL)

Safe, reversible database schema changes for production systems built on Laravel or WordPress, running on MySQL/MariaDB or PostgreSQL.

## When to Activate

- Creating or altering database tables
- Adding/removing columns or indexes
- Running data migrations (backfill, transform)
- Planning zero-downtime schema changes
- Writing Laravel migration files (`php artisan make:migration`)
- Changing a WordPress plugin/theme's custom tables (`dbDelta`, upgrade routines)
- Setting up migration tooling for a new project

## Core Principles

1. **Every change is a migration** — never alter production databases manually. In Laravel that means a migration file; in WordPress a version-guarded upgrade routine.
2. **Migrations are forward-only in production** — rollbacks are done with new forward migrations, not by editing history.
3. **Schema and data migrations are separate** — never mix DDL (create/alter table) and DML (update/backfill rows) in one migration.
4. **Know your engine's DDL semantics** — PostgreSQL has **transactional DDL** (a failed migration rolls back cleanly). MySQL/MariaDB do **not**: every DDL statement implicitly commits, so a multi-step MySQL migration that fails halfway leaves the schema partially changed. Design MySQL migrations to be single-operation and idempotent.
5. **Test migrations against production-sized data** — a migration that works on 100 rows may lock a table for minutes on 10M.
6. **Migrations are immutable once deployed** — never edit a migration that has already run in production; create a new one instead.

## Migration Safety Checklist

Before applying any migration:

- [ ] Migration has both `up` and `down` (or is explicitly marked irreversible)
- [ ] No full table locks on large tables (concurrent index in Postgres; online DDL in MySQL)
- [ ] New columns are nullable or have a default (never add `NOT NULL` without a default on an existing table)
- [ ] Indexes on existing large tables are built non-blocking (`CONCURRENTLY` / `ALGORITHM=INPLACE, LOCK=NONE`), never inline on a hot table
- [ ] Data backfill is a **separate** migration from the schema change
- [ ] On MySQL: migration performs a single DDL operation (no rollback safety net)
- [ ] Tested against a copy of production data
- [ ] Rollback plan documented (Laravel: `down()` verified; WordPress: previous version routine still safe)

## PostgreSQL vs MySQL: The Differences That Bite

| Concern | PostgreSQL | MySQL / MariaDB (InnoDB) |
|---|---|---|
| Transactional DDL | **Yes** — wrap changes, failure rolls back | **No** — each DDL implicitly commits; partial failure = partial schema |
| Non-blocking index | `CREATE INDEX CONCURRENTLY` | `ALGORITHM=INPLACE, LOCK=NONE` (online DDL); no `CONCURRENTLY` |
| Instant add column | Instant since PG 11 (incl. with default) | Instant since MySQL 8.0.12 (`ALGORITHM=INSTANT`) |
| Concurrent index in a transaction | Must run **outside** a tx block | N/A (no transactional DDL anyway) |
| Very large copy-altering ops | Lock-aware, fewer full rewrites | Use `pt-online-schema-change` or `gh-ost` |

The practical upshot: on Postgres you lean on `CONCURRENTLY` and transactions; on MySQL you lean on online-DDL algorithms and, for big tables, external tools.

## PostgreSQL Patterns

### Adding a Column Safely

```sql
-- GOOD: Nullable column, no lock
ALTER TABLE users ADD COLUMN avatar_url TEXT;

-- GOOD: Column with default (Postgres 11+ is instant, no rewrite)
ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT true;

-- BAD: NOT NULL without default on existing table (requires full rewrite)
ALTER TABLE users ADD COLUMN role TEXT NOT NULL;
-- This locks the table and rewrites every row
```

### Adding an Index Without Downtime

```sql
-- BAD: Blocks writes on large tables
CREATE INDEX idx_users_email ON users (email);

-- GOOD: Non-blocking, allows concurrent writes
CREATE INDEX CONCURRENTLY idx_users_email ON users (email);

-- Note: CONCURRENTLY cannot run inside a transaction block.
-- In Laravel this means disabling the migration's transaction (see below).
```

### Renaming a Column (Zero-Downtime)

Never rename directly in production. Use the expand-contract pattern:

```sql
-- Step 1: Add new column (migration 001)
ALTER TABLE users ADD COLUMN display_name TEXT;

-- Step 2: Backfill data (migration 002, data migration)
UPDATE users SET display_name = username WHERE display_name IS NULL;

-- Step 3: Update application code to read/write both columns, deploy

-- Step 4: Stop writing to old column, drop it (migration 003)
ALTER TABLE users DROP COLUMN username;
```

### Large Data Migrations (Batched)

```sql
-- BAD: Updates all rows in one transaction (locks table)
UPDATE users SET normalized_email = LOWER(email);

-- GOOD: Batch update with progress
DO $$
DECLARE
  batch_size INT := 10000;
  rows_updated INT;
BEGIN
  LOOP
    UPDATE users
    SET normalized_email = LOWER(email)
    WHERE id IN (
      SELECT id FROM users
      WHERE normalized_email IS NULL
      LIMIT batch_size
      FOR UPDATE SKIP LOCKED
    );
    GET DIAGNOSTICS rows_updated = ROW_COUNT;
    RAISE NOTICE 'Updated % rows', rows_updated;
    EXIT WHEN rows_updated = 0;
    COMMIT;
  END LOOP;
END $$;
```

## MySQL / MariaDB Patterns

MySQL's defining constraint for migrations: **no transactional DDL**. Keep each migration to one operation, and make it idempotent (`IF NOT EXISTS`, `IF EXISTS`) so a re-run after a partial failure is safe.

### Adding a Column with Online DDL

```sql
-- Adding a column is INSTANT in MySQL 8.0.12+ (metadata-only, no rewrite).
-- Specifying ALGORITHM=INSTANT makes MySQL ERROR if it can't do it instantly,
-- instead of silently falling back to a blocking table copy — which is what
-- you want to discover in review, not in production.
ALTER TABLE users ADD COLUMN avatar_url TEXT, ALGORITHM=INSTANT;

-- If a default/nullable column can't be INSTANT on your version, INPLACE with
-- LOCK=NONE still allows concurrent reads and writes during the change:
ALTER TABLE users ADD COLUMN role VARCHAR(50) NULL, ALGORITHM=INPLACE, LOCK=NONE;

-- BAD: NOT NULL without default — table rewrite on older versions, and MySQL
-- backfills with implicit junk (empty string / 0). Prefer nullable + backfill.
ALTER TABLE users ADD COLUMN role VARCHAR(50) NOT NULL;
```

### Adding an Index (No CONCURRENTLY in MySQL)

```sql
-- MySQL has no CREATE INDEX CONCURRENTLY. Online DDL is the equivalent:
-- concurrent DML is allowed during the index build on InnoDB.
ALTER TABLE users ADD INDEX idx_users_email (email), ALGORITHM=INPLACE, LOCK=NONE;

-- Equivalent CREATE INDEX form:
CREATE INDEX idx_users_email ON users (email) ALGORITHM=INPLACE LOCK=NONE;
```

### Big Tables That Require a Copy: pt-osc / gh-ost

When an `ALTER` can't be done in-place (or would still hold a metadata lock too long on a huge table), use an external online schema-change tool. Both build a shadow copy, keep it in sync, then swap atomically with near-zero downtime.

```bash
# Percona Toolkit: shadow table kept in sync via triggers, then atomic rename
pt-online-schema-change \
  --alter "ADD COLUMN avatar_url TEXT" \
  D=mydb,t=users \
  --execute

# gh-ost: triggerless, reads the binlog (lighter on the primary)
gh-ost \
  --database="mydb" --table="users" \
  --alter="ADD COLUMN avatar_url TEXT" \
  --execute
```

### Batched Data Migration

```sql
-- Batch to avoid one giant transaction / long lock. Loop from the
-- application (or a stored procedure) until 0 rows are affected.
UPDATE users
SET normalized_email = LOWER(email)
WHERE normalized_email IS NULL
LIMIT 5000;
```

## Laravel (PHP)

Laravel 11, 12, and 13 share the same migration API; the examples below apply to all. The one change worth knowing: since **Laravel 11**, modifying columns with `->change()` works natively — the old `doctrine/dbal` dependency is no longer required.

### Workflow

```bash
# Scaffold a migration (name drives the generated stub)
php artisan make:migration create_posts_table
php artisan make:migration add_status_to_posts_table --table=posts

# Apply pending migrations
php artisan migrate

# Apply in production (skips the destructive-operation confirmation prompt)
php artisan migrate --force

# Roll back the last batch / a number of steps
php artisan migrate:rollback
php artisan migrate:rollback --step=1

# Show status
php artisan migrate:status

# Squash old migrations into a single schema dump
php artisan schema:dump

# DEV ONLY — these DROP data:
php artisan migrate:fresh     # drop all tables, re-run everything
php artisan migrate:refresh   # roll back all, re-run everything
```

### Migration File (anonymous class — current style)

```php
<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('users', function (Blueprint $table) {
            $table->id();
            $table->string('email')->unique();
            $table->string('name')->nullable();
            $table->boolean('is_active')->default(true);
            $table->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('users');
    }
};
```

### Adding / Modifying Columns Safely

```php
// GOOD: nullable — no lock trouble
Schema::table('users', function (Blueprint $table) {
    $table->string('avatar_url')->nullable();
});

// GOOD: with default
Schema::table('users', function (Blueprint $table) {
    $table->boolean('is_active')->default(true);
});

// Modifying a column (Laravel 11+, no doctrine/dbal needed).
// GOTCHA: ->change() does NOT preserve existing modifiers. You must
// re-declare every attribute you want to keep, or it will be dropped.
Schema::table('users', function (Blueprint $table) {
    $table->string('name', 100)->nullable()->change();
});
```

### Concurrent Index in PostgreSQL (disable the transaction)

Laravel wraps each migration in a transaction on engines that support transactional DDL (PostgreSQL). Since `CREATE INDEX CONCURRENTLY` can't run inside a transaction, disable it for that migration:

```php
<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

return new class extends Migration
{
    // Prevent Laravel from wrapping this migration in a transaction.
    public $withinTransaction = false;

    public function up(): void
    {
        DB::statement('CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_users_email ON users (email)');
    }

    public function down(): void
    {
        DB::statement('DROP INDEX IF EXISTS idx_users_email');
    }
};
```

On MySQL, drop down to raw online DDL the same way: `DB::statement('ALTER TABLE users ADD INDEX ..., ALGORITHM=INPLACE, LOCK=NONE');`

### Foreign Keys

```php
Schema::table('posts', function (Blueprint $table) {
    $table->foreignId('user_id')->constrained()->cascadeOnDelete();
});
```

### Data Migration (separate file, chunked)

Keep backfills out of the schema migration. `chunkById` avoids loading the whole table into memory and keeps each transaction short.

```php
public function up(): void
{
    DB::table('users')
        ->whereNull('display_name')
        ->orderBy('id')
        ->chunkById(1000, function ($users) {
            foreach ($users as $user) {
                DB::table('users')
                    ->where('id', $user->id)
                    ->update(['display_name' => $user->username]);
            }
        });
}
```

For **very large** backfills, prefer a queued job or a dedicated `php artisan` command run out-of-band, so a long backfill doesn't block your deploy pipeline.

## WordPress (PHP)

WordPress has **no formal migration framework**. Core manages its own schema; your plugin/theme manages its custom tables using `dbDelta()` plus a **stored DB version** you compare on load. Rollbacks aren't a first-class concept — you stay forward-only with version-guarded routines, same as everywhere else.

### The Versioned Upgrade Pattern

`register_activation_hook()` fires only on **activation**, not when a plugin is **updated**. So relying on it alone means schema changes ship but never run for existing installs. Guard with a version check on load:

```php
define('MYPLUGIN_DB_VERSION', '1.2.0');

function myplugin_maybe_upgrade() {
    if (get_option('myplugin_db_version') === MYPLUGIN_DB_VERSION) {
        return; // already up to date
    }
    myplugin_install_or_upgrade_schema();
    update_option('myplugin_db_version', MYPLUGIN_DB_VERSION);
}
add_action('plugins_loaded', 'myplugin_maybe_upgrade');

// Also run on activation so a fresh install is set up immediately:
register_activation_hook(__FILE__, 'myplugin_install_or_upgrade_schema');
```

### Creating / Updating a Table with dbDelta

`dbDelta()` compares your desired `CREATE TABLE` to the current table and issues the needed `CREATE`/`ALTER`. It's safe to call repeatedly — but it is **whitespace- and format-sensitive**:

- Each column on its own line
- **Two spaces** between `PRIMARY KEY` and the definition: `PRIMARY KEY  (id)`
- Use `KEY`, not `INDEX`
- Include the charset/collate from `$wpdb->get_charset_collate()`

```php
function myplugin_install_or_upgrade_schema() {
    global $wpdb;
    require_once ABSPATH . 'wp-admin/includes/upgrade.php';

    $table_name = $wpdb->prefix . 'myplugin_events';
    $charset_collate = $wpdb->get_charset_collate();

    // varchar(191): the safe indexed-column length under utf8mb4 (the classic
    // 767-byte index-prefix limit / 4 bytes per char). Keep it for indexed cols.
    $sql = "CREATE TABLE $table_name (
        id bigint(20) unsigned NOT NULL AUTO_INCREMENT,
        user_id bigint(20) unsigned NOT NULL,
        event_name varchar(191) NOT NULL,
        created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY  (id),
        KEY user_id (user_id)
    ) $charset_collate;";

    dbDelta($sql);
}
```

**dbDelta limitation:** it only **adds and modifies** — it will **not drop** columns or keys you removed from the `CREATE` statement, and it can't reliably do every kind of change. For destructive or complex changes, guard by version and run an explicit statement:

```php
// Runs only once, gated by the version bump in the upgrade routine.
$wpdb->query("ALTER TABLE {$wpdb->prefix}myplugin_events DROP COLUMN legacy_flag");
```

### Data Changes

Use `$wpdb` with **prepared statements**, and batch large updates:

```php
$wpdb->query(
    $wpdb->prepare(
        "UPDATE {$wpdb->prefix}myplugin_events
         SET event_name = %s WHERE event_name = %s LIMIT 5000",
        'signup', 'sign_up'
    )
);
```

## Zero-Downtime Migration Strategy

For critical production changes, follow the expand-contract pattern (framework- and engine-agnostic):

```
Phase 1: EXPAND
  - Add new column/table (nullable or with default)
  - Deploy: app writes to BOTH old and new
  - Backfill existing data (separate, batched migration)

Phase 2: MIGRATE
  - Deploy: app reads from NEW, writes to BOTH
  - Verify data consistency

Phase 3: CONTRACT
  - Deploy: app only uses NEW
  - Drop old column/table in a separate migration
```

### Timeline Example

```
Day 1: Migration adds new_status column (nullable)
Day 1: Deploy app v2 — writes to both status and new_status
Day 2: Run backfill migration for existing rows
Day 3: Deploy app v3 — reads from new_status only
Day 7: Migration drops old status column
```

## Anti-Patterns

| Anti-Pattern | Why It Fails | Better Approach |
|-------------|-------------|-----------------|
| Manual SQL in production | No audit trail, unrepeatable | Laravel migration / WordPress version-guarded routine |
| Editing a deployed migration | Causes drift between environments | Create a new migration instead |
| `NOT NULL` without default | Locks table, rewrites all rows (and MySQL backfills junk) | Add nullable, backfill, then add the constraint |
| Inline index on a large table | Blocks writes during build | `CREATE INDEX CONCURRENTLY` (PG) / online DDL or gh-ost (MySQL) |
| Schema + data in one migration | Hard to roll back, long transactions | Separate migrations |
| Dropping a column before removing code | App errors on the missing column | Remove code first, drop column next deploy |
| Multi-DDL MySQL migration expecting rollback | MySQL has no transactional DDL — partial failure sticks | One operation per migration, idempotent |
| `migrate:fresh` / `migrate:refresh` in production | Drops all data | `php artisan migrate --force` only |
| Relying on `register_activation_hook` for updates (WP) | Doesn't fire on plugin update | Version check on `plugins_loaded` |
| Laravel `->change()` without restating modifiers | Silently drops the omitted modifiers | Re-declare every attribute you want to keep |
