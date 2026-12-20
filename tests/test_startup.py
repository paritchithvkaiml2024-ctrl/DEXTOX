import socket,tempfile,unittest,subprocess,sys
from pathlib import Path
from dev_server import startup_diagnostics,ROOT,protect
from unittest.mock import patch

class StartupTests(unittest.TestCase):
    def test_windows_protection_repairs_descendant_acls(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)/'private'
            directory.mkdir();child=directory/'config.json';child.write_text('{}')
            with patch('dev_server.os.name','nt'),patch('dev_server.subprocess.check_output',return_value='TEST\\owner\n'),patch('dev_server.subprocess.run') as run:
                protect(directory)
            commands=[c.args[0] for c in run.call_args_list]
            self.assertEqual(len(commands),2)
            file_command=next(c for c in commands if c[1]==str(child))
            self.assertTrue(file_command[-1].endswith(':F'))
            self.assertEqual(file_command[-1],'TEST\\owner:F')
            self.assertNotIn('(OI)',file_command[-1])
            for command in commands:
                self.assertIn('/inheritance:r',command)
                self.assertNotIn('Everyone',' '.join(command))
    def test_diagnostics_rejects_conflict_and_invalid_port(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen()
            with self.assertRaisesRegex(RuntimeError,'unavailable'):startup_diagnostics(listener.getsockname()[1])
        with self.assertRaisesRegex(RuntimeError,'between'):startup_diagnostics(0)
    def test_check_from_other_working_directory_does_not_provision(self):
        with tempfile.TemporaryDirectory() as folder:
            private=Path(folder)/'no-data'
            with socket.socket() as probe:
                probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
            result=subprocess.run([sys.executable,'-B',str(ROOT/'dev_server.py'),'--check','--port',str(port),'--directory',str(private)],cwd=folder,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('Startup checks passed',result.stdout)
            self.assertFalse(private.exists())
