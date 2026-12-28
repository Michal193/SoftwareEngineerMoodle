# Independent cloud backup and restore — AB#264

The opt-in worker accepts the source PostgreSQL DSN and destination writer credentials via dedicated secret files, verifies TLS and the expected project/host, rejects the same project as a destination, creates a unique archive and uploads a SHA-256 manifest to a private Supabase bucket. It does not use the shared application .env.

Provide BACKUP_DATABASE_SECRET_FILE, BACKUP_WRITER_SECRET_FILE, BACKUP_EXPECTED_HOST, BACKUP_SOURCE_PROJECT_REF, BACKUP_SUPABASE_URL, BACKUP_SUPABASE_KEY and BACKUP_BUCKET through the approved deployment secret workflow. The destination must be a separate approved project with an upload-only writer and an independent restore identity.

Historical local evidence: a synthetic pg_dump/pg_restore exercise and digest check passed, and the worker's destination adapter passed mocked tests. The split branch needs a new Docker check. No separate destination is confirmed; real cloud upload/restore, Storage files, RPO <= 24 hours and RTO <= 4 hours remain open. Do not activate against production or report cloud verification until completed.
