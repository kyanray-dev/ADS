"""Receiver for sync_store.py, executed over authenticated SSH on the plugin host."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path('/opt/coastfield')
CURRENT = ROOT / 'current'
RELEASES = ROOT / 'releases'
MARKER = 'deploy/source-sync.json'
SNIPPET = Path('/etc/nginx/snippets/coastfield-plugin-download.conf')
PYTHON = '/opt/ad-plugin-server/.venv/bin/python'
EXTRA = '.runtime-packages'
DROPIN = Path('/etc/systemd/system/coastfield-shop.service.d/50-source-sync-python.conf')
IMPORT_PATH = b'[Service]\nEnvironment=PYTHONPATH=/opt/coastfield/current/.runtime-packages\n'
STATIC = {'catalog.json', 'index.html', 'image-credits.html', 'shop.js', 'shop-feedback.js', 'shop-services.js',
          'shop.css', 'detail.css', 'catalog.css', 'brand-mark.svg', 'brand-wordmark.svg'}
BUILD = {'build_shop_bootstrap.py', 'build_shop_pages.cjs', 'build_shop_channels.cjs',
         'deploy/prepare_shop_assets.py'}


def allowed(name):
    if not isinstance(name, str) or '..' in name or name.startswith('/'):
        return False
    return bool(re.fullmatch(r'[a-z][a-z0-9_]*\.py', name)
                or name in {'admin.html', 'public/index.html', 'requirements.txt', 'downloads/plugin.zip', 'deploy/coastfield-plugin-download.conf'} | BUILD
                or (name.startswith('public/shop/') and name[12:] in STATIC)
                or re.fullmatch(r'extension-source/[\w.-]+\.(json|js|css|html)', name)
                or re.fullmatch(r'extension-source/icons/[\w.-]+\.(svg|png)', name)
                or re.fullmatch(r'public/shop/images/(?:[\w.-]+/)*[\w.-]+\.(webp|png|jpe?g|avif|svg)', name)
                or re.fullmatch(r'public/shop/fonts/[\w.-]+\.(css|txt|woff2)', name))


def digest(source):
    with source.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def plan(manifest):
    if (not isinstance(manifest, dict) or not {'server.py','downloads/plugin.zip','public/shop/catalog.json'} <= manifest.keys()
            or not all(allowed(name) and re.fullmatch('[a-f0-9]{64}', value) for name, value in manifest.items())):
        raise ValueError('Invalid sync manifest')
    base = CURRENT.resolve(strict=True)
    marker = base / MARKER
    recorded = json.loads(marker.read_text()) if marker.is_file() else {}
    changed = []
    for name, expected in manifest.items():
        path = base / name
        # On first adoption preserve the existing server-optimized photographs.
        # Thereafter the source hash tracks an explicit edit, even when bytes differ
        # from the optimized production copy or the stamped HTML template.
        if path.is_file() and ((name.startswith('public/shop/images/') and
                                (not recorded or recorded.get(name) == expected)) or
                               (name == 'public/shop/index.html' and recorded.get(name) == expected)):
            continue
        if not path.is_file() or digest(path) != expected:
            changed.append(name)
    return {'base': base.name, 'changed': changed, 'removed': sorted(recorded.keys()-manifest.keys()),
            'managed': marker.is_file()}


def run(args, **kwargs):
    return subprocess.run(args, check=True, stdout=sys.stderr, **kwargs)


def switch(target):
    link = ROOT / ('.next-sync-' + uuid4().hex)
    link.symlink_to(target)
    os.replace(link, CURRENT)


def replace(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.flush()
            temp.chmod(0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def rebuild(stage):
    shop = stage / 'public/shop'
    # Stages share unchanged files through hard links. Every builder-owned writable
    # output is detached before rendering, including gzip copies and routing maps.
    retained = stage / '.retained-cache'
    retained.mkdir()
    for name in ('data','_assets'):
        path = shop / name
        if path.exists():
            path.rename(retained / name)
    for name in ('products','_channels'):
        if (shop / name).exists():
            shutil.rmtree(shop / name)
    for p in [*shop.glob('*.gz'), *(shop/'fonts').glob('*.gz'), shop/'home.html', shop/'sitemap.xml',
              stage/'deploy/nginx-shop-channels.map']:
        p.unlink(missing_ok=True)
    replace(shop/'index.html', (shop/'index.html').read_bytes())
    run(['python3','build_shop_bootstrap.py'],cwd=stage)
    run(['node','build_shop_pages.cjs','public/shop','--origin','https://shop.kyan.uno','--gzip'],cwd=stage)
    run(['node','build_shop_channels.cjs','public/shop/_channels','--origin','https://shop.kyan.uno',
         '--map','deploy/nginx-shop-channels.map'],cwd=stage)
    run(['python3','deploy/prepare_shop_assets.py','public/shop'],cwd=stage)
    # Old HTML cached by browsers must still resolve its immutable revision.
    for folder in retained.iterdir():
        for version in folder.iterdir():
            target = shop / folder.name / version.name
            if not target.exists():
                version.rename(target)
    shutil.rmtree(retained)


def dependencies(stage, previous):
    requirements = stage / 'requirements.txt'
    before = previous / 'requirements.txt'
    # Reuse the previous generation's read-only package tree if the requirements
    # are identical. Never install into the shared legacy interpreter.
    if before.is_file() and before.read_bytes() == requirements.read_bytes():
        return
    target = stage / EXTRA
    if target.exists():
        shutil.rmtree(target)
    pip = ['runuser', '-u', 'coastfield', '--', PYTHON, '-m', 'pip', '--disable-pip-version-check',
           '--no-cache-dir', 'install']
    command = [*pip, '--quiet', '--dry-run', '--no-index', '--report', '-', '-r', str(requirements)]
    probe = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if probe.returncode == 0 and json.loads(probe.stdout)['install'] == []:
        return
    # pip resolves a complete dependency set into this unpublished release and
    # can only write its staging directory. Failed resolution leaves current live.
    target.mkdir(mode=0o755)
    shutil.chown(target, user='coastfield', group='coastfield')
    run([*pip, '--no-compile', '--target', str(target), '-r', str(requirements)])
    run(['chown', '-R', 'root:root', str(target)])


CHECK = """
import os, sys, json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
with TemporaryDirectory() as tmp:
    os.environ.update(ADS_DATA_DIR=tmp, SHOP_PUBLIC_ORIGIN='https://shop.kyan.uno', ADS_ADMIN_PASSWORD='', ONEAPI_API_KEY='')
    from fastapi.testclient import TestClient
    from server import app, store
    from shop_inventory import PRODUCTS
    assert store.path.parent.resolve()==Path(tmp).resolve()
    with ZipFile('downloads/plugin.zip') as z:
        assert not z.testzip()
        manifest=json.loads(z.read('manifest.json'))
        assert manifest['homepage_url']=='https://ad.kyan.uno'
        source=Path('extension-source')
        assert json.loads(z.read('manifest.json'))==json.loads((source/'manifest.json').read_bytes())
        for file in z.namelist():
            if file!='manifest.json':
                assert z.read(file)==(source/file).read_bytes(), file
    assert PRODUCTS and {p.stem for p in Path('public/shop/products').glob('*.html')} == {str(x) for x in PRODUCTS}
    for sku, row in PRODUCTS.items():
        assert (Path('public') / row['image'].lstrip('/')).is_file(),sku
    sku=next(iter(PRODUCTS))
    with TestClient(app, base_url='https://ad.kyan.uno') as c:
        assert c.get('/api/health').json().get('channel')=='server'
        r=c.post('/api/match-ad', json={'message':f'想买 SKU {sku}'});r.raise_for_status();ad=r.json()
        assert ad and ad['id']==sku and ad['product_url']==f'https://shop.kyan.uno/shop/products/{sku}'
        r=c.get(ad['link'],follow_redirects=False)
        assert r.status_code==303 and r.headers['location']==ad['product_url']+'?ref='+ad['tracking_id']
        r=c.get(f'/shop/products/{sku}'); assert r.status_code==200
"""


def restart_live():
    run(['systemctl','restart','coastfield-shop'])
    for _ in range(80):
        status = subprocess.run(['curl','-fsS','--max-time','2','http://127.0.0.1:8126/openapi.json'],
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if status.returncode == 0:
            return
        time.sleep(.25)
    raise RuntimeError('Backend failed its readiness check')


def public_get(path, domain='ad.kyan.uno'):
    return subprocess.check_output(['curl','-fsS','--retry','4','--retry-all-errors','--retry-delay','1','--noproxy','*','--resolve',f'{domain}:443:127.0.0.1',
                                   '--max-time','10','https://'+domain+path])


def cleanup_releases(previous):
    # Only remove generations this deployer created, keeping the latest three
    # plus any explicitly active/rollback target. Existing manual releases are retained.
    managed = sorted(p for p in RELEASES.glob('sync-*') if (p/MARKER).is_file())
    for p in managed[:-3]:
        if p not in (previous, CURRENT.resolve()):
            shutil.rmtree(p)


@contextmanager
def locked():
    with (ROOT / '.source-sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def publish():
    with locked(), tarfile.open(fileobj=sys.stdin.buffer,mode='r|gz') as archive:
        item = archive.next()
        if item is None or item.name != 'sync.json' or not item.isfile() or item.size > 20_000_000:
            raise ValueError('Missing sync manifest')
        control = json.load(archive.extractfile(item))
        manifest = control['manifest']
        diff = plan(manifest)
        previous = CURRENT.resolve()
        if diff['base'] != control['base']:
            raise RuntimeError('Another release was published during transfer; retry')
        stage = RELEASES / ('sync-' + time.strftime('%Y%m%d%H%M%S',time.gmtime())+'-'+uuid4().hex[:8])
        stage.mkdir(mode=0o755)
        try:
            run(['cp','-al',str(previous)+'/.', str(stage)])
            pending = set(diff['changed'])
            while True:
                item = archive.next()
                if item is None:
                    break
                if item.name not in pending or not item.isfile():
                    raise ValueError('Unexpected archive entry')
                target = stage / item.name
                if not target.parent.resolve().is_relative_to(stage):
                    raise ValueError('Source must stay inside the release')
                target.parent.mkdir(parents=True,exist_ok=True)
                target.unlink(missing_ok=True)
                with target.open('wb') as f:
                    shutil.copyfileobj(archive.extractfile(item),f)
                target.chmod(0o644)
                if digest(target) != manifest[item.name]:
                    raise ValueError('Source checksum mismatch: '+item.name)
                pending.remove(item.name)
            if pending:
                raise ValueError('Incomplete archive')
            for name in diff['removed']:
                if not allowed(name):
                    raise ValueError('Unexpected removal')
                (stage/name).unlink(missing_ok=True)
            changes = set(diff['changed']+diff['removed'])
            if any(name.startswith('public/shop/') or name in BUILD for name in changes):
                rebuild(stage)
            for name in diff['changed']:
                if name.startswith('extension-source/') and name.endswith('.js'):
                    run(['node','--check',str(stage/name)])
            dependencies(stage, previous)
            check_env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONPATH': str(stage/EXTRA)}
            run(['runuser', '-u', 'coastfield', '--', PYTHON, '-B', '-c', CHECK],cwd=stage,env=check_env)
            replace(stage / MARKER,json.dumps(manifest,sort_keys=True).encode())
            if CURRENT.resolve()!=previous:
                raise RuntimeError('Active release changed while staging')
            old_config = SNIPPET.read_bytes()
            next_config = (stage / 'deploy/coastfield-plugin-download.conf').read_bytes()
            if old_config not in (next_config, (previous/'deploy/coastfield-plugin-download.conf').read_bytes()):
                raise RuntimeError('Plugin download configuration changed independently')
            add_path = (stage/EXTRA).is_dir() and not DROPIN.exists()
            if DROPIN.exists() and DROPIN.read_bytes()!=IMPORT_PATH:
                raise RuntimeError('The backend package path is managed by another configuration')
            switch(stage)
            try:
                if add_path:
                    DROPIN.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
                    replace(DROPIN,IMPORT_PATH)
                    run(['systemctl','daemon-reload'])
                if old_config != next_config:
                    replace(SNIPPET,next_config)
                restart_live()
                run(['nginx','-t'])
                run(['systemctl','reload','nginx'])
                if hashlib.sha256(public_get('/download/plugin.zip')).hexdigest()!=manifest['downloads/plugin.zip']:
                    raise RuntimeError('Public extension download does not match the release')
                if hashlib.sha256(public_get('/extension/')).hexdigest()!=manifest['public/index.html']:
                    raise RuntimeError('Public installation page does not match the release')
                sku = json.loads((stage/'public/shop/catalog.json').read_bytes())[0]['id']
                if f'data-ssr-product="{sku}"'.encode() not in public_get('/shop/products/'+str(sku),'shop.kyan.uno'):
                    raise RuntimeError('Public storefront failed its readiness check')
            except BaseException:
                switch(previous)
                if add_path:
                    DROPIN.unlink(missing_ok=True)
                    run(['systemctl','daemon-reload'])
                if old_config != next_config:
                    replace(SNIPPET,old_config)
                restart_live()
                run(['systemctl','reload','nginx'])
                raise
        except BaseException:
            if CURRENT.resolve()!=stage:
                shutil.rmtree(stage)
            raise
        cleanup_releases(previous)
        return {'release':stage.name}


if __name__=='__main__':
    print(json.dumps(publish() if sys.argv[1]=='publish' else plan(json.load(sys.stdin))))
