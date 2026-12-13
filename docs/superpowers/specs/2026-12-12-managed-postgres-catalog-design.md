# Managed Postgres catalog

Date: 2026-12-12

A workspace admin can create a managed Postgres catalog from the data catalog page that already creates Iceberg and connected Postgres catalogs. CompassX creates a database for that catalog on the platform Postgres server, the same server that holds the account database and the system database. From that catalog the existing Create schema and Create table actions run real `CREATE SCHEMA` and `CREATE TABLE` statements. A table can include vector columns. Delete drops the database object, then removes the catalog record.

Connected Postgres catalogs stay on their current path: a user-supplied connection, live schema browse, sync, and metadata-only delete. File upload, notebook table writes, and SQL warehouse queries are unchanged for Iceberg and connected Postgres. They are not added for managed catalogs in this slice.

## Decisions

- Catalog type is `managed_postgres`. It is a third option in the existing Create catalog dialog.
- One database per catalog. The database name is the catalog name. Account database `compassx_account` (or `SYSTEM_DB_NAME`) and system database `compassx_system` (or `DATA_DB_NAME`) are never used for these objects.
- The server is the platform server already used to create those two databases: `PG_HOST`, `PG_PORT`, `PG_USER`, and `PG_PASSWORD`, through the `postgres` maintenance database. A custom server is out of this slice.
- Schemas and tables are saved as catalog records after the database statement succeeds. The tree lists those records. Sample rows run `SELECT *` against the managed database.
- Vector is a column type on the existing Create table column builder. The user sets the dimension. A cosine similarity index is optional and off unless checked.
- Privileges stay as they are. Creating a catalog requires a workspace admin. Creating a schema requires `CREATE` on the catalog. Creating a table requires `CREATE` on the schema. Delete requires `MANAGE` on the object.

## Names

Catalog, schema, table, and column names are trimmed, lowercased, then checked against `^[a-z][a-z0-9_]{0,62}$`. The stored catalog name and `database_name` are that lowercase value, so they match the database. A name that fails the check returns 400 and runs no database statement.

These database names are refused for a managed catalog: `postgres`, the configured account database name, and the configured system database name. The check uses the lowercase name.

## Create catalog

The dialog gains the option Managed Postgres. Iceberg still shows storage. Connected Postgres still shows connection and database. Managed Postgres shows name and description only. The client does not send `connection_id` or `database_name`.

The server, in order:

1. Reject a duplicate catalog name, a bad name, or a protected database name with 400.
2. On the maintenance database, with autocommit, reject the request with 400 when `pg_database` already contains that name. Otherwise run `CREATE DATABASE "{name}"`.
3. Connect to the new database and run `CREATE EXTENSION IF NOT EXISTS vector`.
4. Insert `UnifiedCatalog` with `catalog_type=managed_postgres`, `database_name` set to the name, and `connection_id` empty.

If step 3 or step 4 fails, the server drops the new database and saves no catalog row. The API returns 400 with the database error for a failed statement, and 500 when saving the catalog row fails after the database exists.

## Create schema

Create schema is offered on a managed catalog the same way it is offered on an Iceberg catalog. The dialog is the existing one. The storage override stays hidden for this type.

The server checks `CREATE` on the catalog, validates the name, and rejects a schema that already exists in the catalog. It then runs `CREATE SCHEMA "{name}"` in the catalog database. The `UnifiedCatalogSchema` row is inserted only after that statement succeeds. If the insert fails, the server drops that schema and returns 500.

## Create table

Create table stays on the schema Create menu and uses the existing column builder. For a managed catalog the button stays disabled until the table name is valid and every column has a valid name. At least one column is required. A vector column also needs a dimension, an integer from 1 to 2000. The cosine checkbox is shown only on a vector column and defaults to off. Duplicate column names in the form are rejected.

The request goes to the existing create-table route, not the Iceberg table route. `TableCreate` gains an optional column list. That list is used only when the catalog type is `managed_postgres`. For Iceberg and connected Postgres the list is ignored and those routes keep their current behavior. A call to the Iceberg table route with a managed catalog returns 400.

Each column has `name`, `data_type`, `nullable`, and for vector columns `dimension` plus `similarity_index` of `cosine` or empty. Duplicate column names return 400.

Type mapping:

| Form type | Postgres type |
| --- | --- |
| string | TEXT |
| int32 | INTEGER |
| int64 | BIGINT |
| float32 | REAL |
| float64 | DOUBLE PRECISION |
| bool | BOOLEAN |
| date | DATE |
| timestamp | TIMESTAMP WITH TIME ZONE |
| decimal | NUMERIC |
| binary | BYTEA |
| json | JSONB |
| vector | vector({dimension}) |

Nullable columns are `NULL`. Others are `NOT NULL`.

The server runs `CREATE TABLE "{schema}"."{table}" (...)`. For each vector column whose similarity index is `cosine`, it then runs:

`CREATE INDEX "{index}" ON "{schema}"."{table}" USING hnsw ("{column}" vector_cosine_ops)`

`index` is `{table}_{column}_cosine` when that fits in 63 characters. Otherwise it is the first 50 characters of `{table}_{column}`, an underscore, and the first 12 hex characters of the SHA-256 of `{table}_{column}`. If any statement fails, the server drops the table and saves no table row. On success it stores `UnifiedCatalogTable` with `table_type=managed_postgres`, `source_database` and `pg_schema` and `pg_table` set, `connection_id` empty, and one `UnifiedCatalogColumn` per column. A vector column stores `dimension` and `similarity_index` in its `properties`.

`CatalogTableType` gains `managed_postgres`. The column is a non-native enum, so this slice adds no migration.

## Delete

Delete uses the existing confirmation. The managed catalog warning says the database will be dropped. The managed schema warning says the schema will be dropped. The managed table warning says the table will be dropped.

- Delete table runs `DROP TABLE IF EXISTS "{schema}"."{table}"`, then deletes the catalog table row. A failed drop leaves the row and returns 400.
- Delete schema keeps the current blockers: a schema that still has a notebook or a dashboard is not dropped. When those checks pass, the server runs `DROP SCHEMA IF EXISTS "{schema}" CASCADE`, then deletes the schema row. A failed drop leaves the row and returns 400.
- Delete catalog runs `DROP DATABASE "{name}" WITH (FORCE)` on the maintenance connection, then deletes the catalog row. It refuses, before the drop, when the stored database name is `postgres`, the account database, or the system database. A failed drop leaves the catalog row and returns 400.

Connected Postgres delete remains metadata-only. Its warning text stays as it is.

## Browse and sample

`list_catalogs` keeps live schema browse on `catalog_type == "postgres"` only. A managed catalog lists the schemas and tables saved in the catalog.

Sample data, for `table_type == managed_postgres`, connects with `PG_*` to `source_database` and runs `SELECT * FROM "{pg_schema}"."{pg_table}" LIMIT %s` with the existing default limit of 100. Values, including vectors, are rendered with the same string conversion the connected Postgres sample already uses.

Sync stays available only for a connected Postgres catalog.

## Guards on paths this slice does not add

File upload and the notebook table-write route return 400 when the target catalog type is `managed_postgres`, so those calls do not fall through into an Iceberg table. Their Iceberg and connected Postgres behavior stays. The SQL warehouse resolver is not changed and does not treat `managed_postgres` as a connected Postgres catalog.

## Errors

Database failures during create or delete return 400 with the database message, except a catalog-row save that fails after a successful `CREATE DATABASE`, which returns 500 after dropping that database. Permission failures stay on the existing guard responses. A missing catalog, schema, or table stays a 404 from the existing routes.

## Tests

Backend unit tests, with the database calls mocked:

- A bad catalog name and a protected database name return before any create statement.
- Create catalog issues `CREATE DATABASE` and `CREATE EXTENSION IF NOT EXISTS vector`, then stores `managed_postgres` with an empty connection.
- A failed extension drops the new database and stores no catalog row.
- Create table SQL uses `vector(1536)` and adds the cosine index only when `similarity_index` is `cosine`.
- A failed index drops the table and stores no table row.
- Delete catalog refuses the account database name, the system database name, and `postgres`.
- Listing a managed catalog uses saved schemas. The connected Postgres browse function is not called.
- File upload against a managed catalog returns 400.

The catalog page is checked in the browser. The type list includes Managed Postgres. That type shows name and description. A vector column in the existing column builder shows dimension and the cosine checkbox. Iceberg still shows storage. Connected Postgres still shows connection and database.

## Out of scope

A user-supplied Postgres server. SQL warehouse queries over managed tables. Loading rows from a file or a notebook. Insert and update screens. Editing columns after create. An index type other than optional cosine HNSW.
