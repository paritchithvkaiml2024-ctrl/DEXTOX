"""Encrypted SQLite snapshots. Restore only to a NEW disposable destination.

Keys are supplied by the operator, never stored with or printed beside the backup.
This encrypts the entire backup, not the live SQLite database.
"""
import sqlite3
import os
import tempfile
from contextlib import closing
from pathlib import Path
from cryptography.fernet import Fernet


def encrypted_backup(source, backup_key):
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)) as live:
        with closing(sqlite3.connect(':memory:')) as snapshot:
            live.backup(snapshot)
            if snapshot.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise ValueError('Database integrity check failed.')
            return Fernet(backup_key).encrypt(snapshot.serialize())


def restore_new(payload, backup_key, destination):
    destination=Path(destination)
    if destination.exists():raise FileExistsError('Restore destination must not exist.')
    plaintext=Fernet(backup_key).decrypt(payload)
    with closing(sqlite3.connect(':memory:')) as snapshot:
        snapshot.deserialize(plaintext)
        if snapshot.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Invalid backup.')
        if snapshot.execute('PRAGMA user_version').fetchone()[0]!=6:raise ValueError('Unsupported schema.')
        # Finish the restore privately before atomic, no-clobber publication.
        descriptor,temporary=tempfile.mkstemp(prefix='.dextrox-restore-',dir=destination.parent)
        os.close(descriptor)
        try:
            with closing(sqlite3.connect(temporary)) as restored:
                snapshot.backup(restored)
                if restored.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Restore integrity failed.')
            os.link(temporary,destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
