import tempfile,unittest
from contextlib import closing
from pathlib import Path
from cryptography.fernet import Fernet,InvalidToken
from memory import Store
from backup import encrypted_backup,restore_new
from unittest.mock import patch

class BackupTests(unittest.TestCase):
    def test_restore_failure_does_not_publish_partial_database(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'source',Fernet.generate_key(),90)
            backup_key=Fernet.generate_key();sealed=encrypted_backup(store.path,backup_key)
            destination=Path(folder)/'restored.sqlite3';original=sqlite3.connect
            def unavailable(path,*args,**kwargs):
                if path==':memory:':return original(path,*args,**kwargs)
                raise sqlite3.OperationalError('Synthetic destination unavailable')
            with patch('backup.sqlite3.connect',side_effect=unavailable):
                with self.assertRaises(sqlite3.OperationalError):restore_new(sealed,backup_key,destination)
            self.assertFalse(destination.exists(),'A failed restore must not publish a partial target')
            self.assertEqual(list(Path(folder).glob('.dextrox-restore-*')),[])
    def test_encrypted_snapshot_disposable_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            key=Fernet.generate_key();backup_key=Fernet.generate_key();store=Store(Path(folder)/'source',key,90)
            item=store.save('fictional','memory',{'subject':'Private fictional fact'})
            sealed=encrypted_backup(store.path,backup_key)
            self.assertNotIn(b'SQLite format',sealed);self.assertNotIn(b'Private fictional fact',sealed)
            restored=Path(folder)/'restored.sqlite3';restore_new(sealed,backup_key,restored)
            import sqlite3,json
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                value=db.execute('SELECT ciphertext FROM records WHERE id=?',(item['id'],)).fetchone()[0]
                self.assertEqual(json.loads(Fernet(key).decrypt(value))['subject'],'Private fictional fact')
            with self.assertRaises(FileExistsError):restore_new(sealed,backup_key,store.path)
            with self.assertRaises(InvalidToken):restore_new(sealed,Fernet.generate_key(),Path(folder)/'wrong.sqlite3')
