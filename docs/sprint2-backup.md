# Independent cloud backup and restore — AB#264

The opt-in worker dumps PostgreSQL through TLS from the configured Supabase project and host. It sends the archive to a private destination with a unique key, then uploads its SHA-256 manifest. A backup is complete when both objects are present and the archive matches the manifest. An archive left behind by a failed manifest upload is not a recovery point. The worker uses a standalone Compose file and server-only secrets.

## Amazon S3

1. In an approved AWS account, use a private **general purpose** S3 bucket with Block Public Access and SSE-S3. Substitute the bucket name in `infra/backup/s3-bucket-policy.json` and apply it to the bucket. The policy explicitly denies writes under `moodle/` that omit `If-None-Match: *`. Apply the 30-day lifecycle template if it matches the team's retention policy.
2. Give the dedicated writer only the policy in `infra/backup/s3-writer-policy.json`, with the same bucket name. Give a separate restore identity `s3:GetObject` on `moodle/*` and, if needed to discover recovery points, `s3:ListBucket` scoped to that prefix. Keep restore credentials out of the worker.
3. In the worker's dedicated environment file, set `BACKUP_DESTINATION=s3`, `BACKUP_BUCKET`, `BACKUP_S3_REGION`, and `BACKUP_S3_EXPECTED_BUCKET_OWNER` (the bucket owner's 12-digit AWS account ID). Set `BACKUP_EXPECTED_HOST` and `BACKUP_SOURCE_PROJECT_REF` for the approved QA source. In the deployment secret manager, map `BACKUP_DATABASE_SECRET_FILE` to the PostgreSQL DSN file and `BACKUP_WRITER_SECRET_FILE` to a JSON file with `access_key_id`, `secret_access_key`, and an optional `session_token`. Only the worker needs to read these files.
4. Start the worker with `docker compose --env-file /path/to/backup.env -f docker-compose.backup.yml up --build`. It runs once at startup and then at 03:00 Israel time. It sends the expected account ID, SHA-256, encryption and the create-only precondition on each single PUT. It stops after an upload error and does not retry as an unconditional write.
5. In a synthetic cloud test, upload with the writer, then confirm that omitting the precondition is denied, a duplicate conditional PUT fails, and writer download/list/delete are denied. Download an archive and its manifest with the restore identity, compare size and SHA-256, and restore into a separate disposable database. Test cleanup by the approved lifecycle policy, plus the real RTO and RPO.

The worker uses the Amazon S3 endpoint and ignores SDK endpoint overrides. It uses single PUT requests; check the [Amazon S3 single-operation size limit](https://docs.aws.amazon.com/AmazonS3/latest/userguide/upload-objects.html) before scheduling large backups. See [AWS conditional write enforcement](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html) for the bucket-side control.

For eligible accounts, the AWS Free Plan can host a short test. It expires after six months or when the credits run out, whichever comes first. Confirm the team's account eligibility and how recovery points will be retained before enabling scheduled backups. [AWS Free Plan terms](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)

## Supabase Storage

Supabase Storage remains the default destination. In addition to the common source and secret file settings, provide `BACKUP_SUPABASE_URL`, `BACKUP_SUPABASE_KEY` and optionally `BACKUP_BUCKET` (defaults to `backups`). The destination must be a separate approved Supabase project. The writer JSON contains `email` and `password` for its upload-only user.

## Include an approved Storage export

Prepare a completed export in its own directory, organized as `<bucket>/<object path>`. Use the approved QA account and fixture scope to prepare the export. Enable the optional read-only mount by adding `-f docker-compose.backup.storage.yml` after the base Compose file and setting `BACKUP_STORAGE_EXPORT_DIR` to that directory's host path. Keep the export unchanged while the worker runs. The worker packages the supplied regular files into `storage.zip`, preserving relative paths. It uploads both the database dump and the ZIP before publishing the completion manifest. An unreadable export, symbolic link or failed ZIP upload prevents publication of a completed manifest.

For recovery, download the ZIP named in `storage_export` with the database archive and manifest. Check the size and SHA-256 for both objects, extract into an empty local directory, and restore the files under their original bucket-relative paths in a disposable environment. The manifest records how many files were included, including zero if the supplied export was empty. The export is prepared separately from the PostgreSQL snapshot, so coordinate their snapshot timing when exact correspondence is required.

## Backblaze B2 free-tier evaluation

The current QA size estimate was about 84 MB for 30 daily full snapshots, within the first 10 GB of included storage. A private bucket and separate write/read application keys are available. Those capabilities cover capacity and separation of access. B2's documented S3 Put Object interface does not list the create-only `If-None-Match` request header, and its bucket policy API requires access to the Enterprise Web Console. Versioning preserves older versions, while writing the same key can change what is returned by name. The free tier therefore has no verified way to enforce the no-overwrite requirement for this worker. [B2 transaction pricing](https://www.backblaze.com/cloud-storage/transaction-pricing) · [Application-key capabilities](https://www.backblaze.com/docs/cloud-storage-s3-compatible-app-keys) · [S3 Put Object](https://www.backblaze.com/apidocs/s3-put-object) · [Bucket policy availability](https://www.backblaze.com/apidocs/putbucketpolicy) · [B2 versioning](https://www.backblaze.com/docs/cloud-storage-s3-compatible-api-bucket-versions)

## What the drill covers

The Core suite passed 312 tests with the worker dependencies installed. The worker image built and failed closed with missing settings while offline. In a local AWS emulator, the worker uploaded the database and manifest, rejected a repeat upload at the same key, and a separate reader verified the digest and downloaded the archive. PostgreSQL 17 restored five matching Auth/profile records and one Storage metadata record from that download. The AWS bucket policy was checked against the template and provider documentation. Its enforcement must be tested in the approved cloud bucket.

The PostgreSQL archive includes Storage metadata. Automated retrieval of the actual Storage files from the source project, the scheduled QA run, and cloud-based RPO ≤24 hours and RTO ≤4 hours remain separate acceptance steps.
