-- The application role (ticketing_app, created by infra/postgres/create-app-user.sh) reads and writes data but
-- never changes the schema. Grants name the tables explicitly so that yoyo's own tracking tables stay out
-- of the application's reach; default privileges cover every table later migrations create.
GRANT USAGE ON SCHEMA public TO ticketing_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON processed_events, trip_read_model TO ticketing_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ticketing_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ticketing_app;
