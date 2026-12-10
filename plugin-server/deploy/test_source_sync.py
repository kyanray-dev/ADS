"""Regression checks for immutable release staging and rollback."""
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sync_receiver as receiver


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.releases = self.root / 'releases'
        self.base = self.releases / 'old'
        self.current = self.root / 'current'
        self.snippet = self.root / 'download.conf'
        self.snippet.write_bytes(b'old route')
        (self.base / 'deploy').mkdir(parents=True)
        self.current.symlink_to(self.base)
        self.original = {'server.py': b'old backend', 'downloads/plugin.zip': b'official',
                         'requirements.txt': b'fastapi', 'public/shop/catalog.json': b'[{"id":2005}]', 'public/index.html': b'install',
                         'deploy/coastfield-plugin-download.conf': b'old route'}
        for name, data in self.original.items():
            file = self.base / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        self.next = {**self.original, 'server.py': b'new backend', 'deploy/coastfield-plugin-download.conf': b'new route'}
        self.config = patch.multiple(receiver, ROOT=self.root, CURRENT=self.current, RELEASES=self.releases,
                                     SNIPPET=self.snippet, DROPIN=self.root/'runtime.conf', run=self.run_stage, public_get=self.read_public)
        self.config.start()
        self.addCleanup(self.config.stop)

    def run_stage(self, args, **kwargs):
        if args[0] == 'cp':
            shutil.copytree(self.base, Path(args[-1]), copy_function=os.link, dirs_exist_ok=True)
        elif args[0] == 'runuser':
            self.assertEqual(self.current.resolve(),self.base)

    def read_public(self, path, domain=None):
        if path == '/download/plugin.zip':
            return (self.current / 'downloads/plugin.zip').read_bytes()
        if path == '/extension/':
            return (self.current / 'public/index.html').read_bytes()
        return b'data-ssr-product="2005"'

    def publish(self, files=None):
        files = self.next if files is None else files
        manifest = {n: hashlib.sha256(d).hexdigest() for n,d in files.items()}
        diff = receiver.plan(manifest)
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode='w:gz') as out:
            control = json.dumps({'base':self.base.name, 'manifest':manifest}).encode()
            for name, data in [('sync.json',control)] + [(n,files[n]) for n in diff['changed']]:
                entry=tarfile.TarInfo(name)
                entry.size=len(data)
                out.addfile(entry,io.BytesIO(data))
        payload.seek(0)
        with patch.object(sys, 'stdin', SimpleNamespace(buffer=payload)):
            return receiver.publish(), manifest

    def test_publish_verify_and_repeat_without_overwriting_previous(self):
        with patch.object(receiver,'restart_live'):
            _, manifest = self.publish()
        self.assertEqual((self.current/'server.py').read_bytes(), b'new backend')
        self.assertEqual((self.base/'server.py').read_bytes(), b'old backend')
        self.assertEqual(self.snippet.read_bytes(), b'new route')
        self.assertEqual(receiver.plan(manifest)['changed'],[])
        self.assertEqual((self.current/'downloads/plugin.zip').stat().st_ino,(self.base/'downloads/plugin.zip').stat().st_ino)

    def test_failed_readiness_rolls_back_backend_and_routing(self):
        with patch.object(receiver, 'restart_live', side_effect=[RuntimeError('not ready'),None]) as restart:
            with self.assertRaisesRegex(RuntimeError,'not ready'):
                self.publish()
        self.assertEqual(restart.call_count,2)
        self.assertEqual(self.current.resolve(), self.base)
        self.assertEqual(self.snippet.read_bytes(), b'old route')
        self.assertEqual((self.base/'server.py').read_bytes(), b'old backend')
        self.assertEqual(list(self.releases.iterdir()), [self.base])

    def test_excludes_local_editions_and_secrets_from_production(self):
        for name in ['.env','data/research.sqlite3','downloads/plugin-local.zip','local-extension/background.js',
                     '../server.py','public/shop/../../.env']:
            self.assertFalse(receiver.allowed(name),name)


if __name__ == '__main__':
    unittest.main()
