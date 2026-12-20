# Database verification

```json
{
  "path": "C:\\Users\\DELL\\Downloads\\dextox-workflow(4)\\dextox\\.dev-demo\\database\\records.sqlite3",
  "schema_version": 6,
  "integrity": "ok",
  "tables": [
    "records",
    "audit",
    "revoked_tokens",
    "audit_events",
    "record_versions",
    "credentials",
    "assignments",
    "reminders",
    "item_feedback",
    "activity_sessions",
    "assistance_preferences"
  ],
  "foreign_keys": [],
  "record_count": 29
}
```

Read-only live schema/integrity inspection. Schema 6 retained. records has a composite primary key; logical patient isolation is enforced by scoped SQL and authorization, not a declared patient foreign-key graph. Sensitive JSON payloads/embeddings are application encrypted; metadata and audit IDs are not fully encrypted. Credential digests are not plaintext bearer tokens.

Fresh regression includes rollback, concurrent confirmations, preference history, encrypted message/transaction retention, expiry and restart-opened Store persistence. Disposable backup/restore tests verify decryption with the original application key and reject wrong backup keys/existing targets. No destructive live-data recovery was performed. Power-loss/corrupt-storage recovery remains unverified.
