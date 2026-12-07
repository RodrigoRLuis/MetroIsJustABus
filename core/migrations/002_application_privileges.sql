-- The application role (core_app, created by infra/postgres/create-app-user.sh) reads and writes data but
-- never changes the schema. Grants name the tables explicitly so that yoyo's own tracking tables stay out
-- of the application's reach; default privileges cover every table later migrations create.
GRANT USAGE ON SCHEMA public TO core_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON outbox_events TO core_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO core_app;
