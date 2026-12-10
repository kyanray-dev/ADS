"""Build the two plugin editions and publish changed runtime files from this Mac."""
import argparse
import ast
import fcntl
import hashlib
import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / 'plugin-server'
STATE = Path.home() / 'Library/Application Support/YouDianDongXi/plugin-sync'
LABEL = 'uno.kyan.plugin-sync'
PLIST = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
PRODUCTION = 'https://ad.kyan.uno'
LOCAL = 'http://127.0.0.1:8127'
RECEIVER = Path(__file__).with_name('sync_receiver.py')
STATIC = {'index.html', 'image-credits.html', 'catalog.json', 'shop.js', 'shop-feedback.js', 'shop-services.js',
          'shop.css', 'detail.css', 'catalog.css', 'brand-mark.svg', 'brand-wordmark.svg'}


def sha(path):
    hash_ = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            hash_.update(chunk)
    return hash_.hexdigest()


def stored(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def save(path, value):
    temporary = path.with_suffix('.new')
    temporary.write_text(json.dumps(value, separators=(',', ':'), sort_keys=True))
    temporary.replace(path)


def inputs():
    result = {}
    # Follow imports from the ASGI entry point. Local runners, experiments, test
    # fixtures and arbitrary files in the workspace are outside the deployment.
    pending = [SERVER / 'server.py']
    while pending:
        p = pending.pop()
        if p.name in result:
            continue
        result[p.name] = p
        for node in ast.walk(ast.parse(p.read_bytes(), filename=str(p))):
            if isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else []
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                dependency = SERVER / (name.split('.')[0] + '.py')
                if dependency.is_file():
                    pending.append(dependency)
    for name in ('admin.html', 'public/index.html', 'build_plugin.py', 'build_shop_bootstrap.py',
                 'build_shop_pages.cjs', 'build_shop_channels.cjs', 'deploy/prepare_shop_assets.py',
                 'deploy/coastfield-plugin-download.conf',
                 'requirements.txt'):
        result[name] = SERVER / name
    for name in STATIC:
        result['public/shop/' + name] = SERVER / 'public/shop' / name
    shop = SERVER / 'public/shop'
    for folder, extensions in [('images', {'.webp', '.png', '.jpg', '.jpeg', '.avif', '.svg'}),
                               ('fonts', {'.woff2', '.css', '.txt'})]:
        for p in (shop / folder).rglob('*'):
            if p.suffix.lower() in extensions and p.is_file():
                result[p.relative_to(SERVER).as_posix()] = p
    for p in (ROOT / 'plugin').iterdir():
        if p.suffix in {'.json', '.js', '.css', '.html'} and p.is_file():
            result['extension-source/' + p.name] = p
    for p in (ROOT / 'plugin/icons').iterdir():
        if p.suffix in {'.png', '.svg'} and p.is_file():
            result['extension-source/icons/' + p.name] = p
    return result


def inventory(files, cache):
    manifest, metadata = {}, {}
    for name, path in sorted(files.items()):
        if path.is_symlink():
            raise ValueError(f'Unsupported source symlink: {name}')
        stat = path.stat()
        stamp = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        prior = cache.get(name)
        digest = prior[-1] if prior and prior[:-1] == stamp else sha(path)
        manifest[name] = digest
        metadata[name] = stamp + [digest]
    return manifest, metadata


def packages():
    subprocess.run([sys.executable, str(SERVER / 'build_plugin.py')], cwd=ROOT, check=True)
    folder = SERVER / 'downloads'
    for name, origin in [('plugin.zip', PRODUCTION), ('plugin-local.zip', LOCAL)]:
        with ZipFile(folder / name) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            if archive.testzip() is not None or manifest['homepage_url'] != origin:
                raise ValueError(f'Wrong plugin edition: {name}')


def ssh(args, operation, payload=None, upload=None):
    # Receiver is supplied privately for this invocation, never served over HTTP.
    code = 'python3 -c ' + shlex.quote(RECEIVER.read_text()) + ' ' + operation
    command = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'StrictHostKeyChecking=yes',
               '-o', 'IdentitiesOnly=yes', '-o', 'ServerAliveInterval=20', '-o', 'ServerAliveCountMax=3', '-i', str(args.key.expanduser()), '--', args.host, code]
    kw = {'stdin': upload} if upload else {'input': json.dumps(payload).encode()}
    result = subprocess.run(command, stdout=subprocess.PIPE, **kw)
    if result.returncode:
        raise RuntimeError(f'Remote {operation} failed (exit {result.returncode})')
    return json.loads(result.stdout)


def sync(args):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'lock').open('a') as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        previous = stored(STATE / 'last.json')
        files = inputs()
        previous_files = stored(STATE / 'files.json')
        manifest, cached = inventory(files, previous_files)
        if cached != previous_files:
            save(STATE / 'files.json', cached)
        bundle_inputs = {k: v for k, v in manifest.items() if k == 'build_plugin.py' or k.startswith('extension-source/')}
        built = stored(STATE / 'bundles.json')
        requires_build = bundle_inputs != built.get('inputs')
        for name in ('plugin.zip', 'plugin-local.zip'):
            p = SERVER / 'downloads' / name
            requires_build |= not p.is_file() or sha(p) != built.get(name)
        requires_build |= any(not (SERVER / 'downloads' / edition / 'manifest.json').is_file()
                              for edition in ('local-extension', 'server-extension'))
        if requires_build:
            node = shutil.which('node') or '/Applications/ChatGPT.app/Contents/Resources/node'
            for name in bundle_inputs:
                if name.endswith('.js') and name.startswith('extension-source/'):
                    subprocess.run([node,'--check',str(files[name])],check=True)
            packages()
            save(STATE / 'bundles.json', {'inputs': bundle_inputs, **{
                name: sha(SERVER / 'downloads' / name) for name in ('plugin.zip','plugin-local.zip')}})
        online = SERVER / 'downloads/plugin.zip'
        files['downloads/plugin.zip'] = online
        manifest['downloads/plugin.zip'] = sha(online)
        receiver = sha(RECEIVER)
        if (not args.force and not args.check and previous.get('manifest') == manifest
                and previous.get('receiver') == receiver and previous.get('host') == args.host):
            return
        if args.check:
            print('Sync inputs OK:', len(manifest), 'files; both package origins verified.')
            return
        plan = ssh(args, 'plan', manifest)
        if plan['changed'] or plan['removed'] or not plan['managed']:
            with tempfile.TemporaryFile() as stream:
                with tarfile.open(fileobj=stream, mode='w:gz', compresslevel=2) as archive:
                    with tempfile.TemporaryFile() as control:
                        data = json.dumps({'base': plan['base'], 'manifest': manifest}).encode()
                        control.write(data)
                        control.seek(0)
                        info = tarfile.TarInfo('sync.json')
                        info.size = len(data)
                        archive.addfile(info, control)
                    for name in plan['changed']:
                        if name not in files or sha(files[name]) != manifest[name]:
                            raise RuntimeError('Source changed during sync; retrying on the next scan')
                        archive.add(files[name], arcname=name, recursive=False)
                stream.seek(0)
                result = ssh(args, 'publish', upload=stream)
        else:
            result = {'release': plan['base']}
        save(STATE / 'last.json', {'release': result['release'], 'manifest': manifest, 'receiver': receiver, 'host': args.host})
        print('Synchronized', result['release'], flush=True)


def watch(args):
    with (STATE / 'watcher.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        print('Watching',ROOT,'every 30 seconds',flush=True)
        save(STATE / 'watcher.json', {'pid':os.getpid()})
        while (STATE / 'enabled').is_file():
            config = stored(STATE / 'enabled')
            # A fresh process reads current build/receiver code and frees hash
            # metadata between scans. A failed network/build retries independently.
            subprocess.run([sys.executable,str(Path(__file__).resolve()),'sync','--host',config['host'],
                            '--key',config['key']],check=False)
            time.sleep(30)


def start(args):
    if not (STATE / 'enabled').is_file():
        return
    with (STATE / 'watcher.lock').open('a') as probe:
        try:
            fcntl.flock(probe,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
    log=STATE / 'sync.log'
    if log.exists() and log.stat().st_size > 4_000_000:
        log.replace(STATE / 'sync.previous.log')
    with log.open('ab', buffering=0) as output:
        subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'watch'], stdin=subprocess.DEVNULL,
                         stdout=output,stderr=output,start_new_session=True,close_fds=True)


def install(args):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    save(STATE / 'enabled', {'host':args.host,'key':str(args.key.expanduser())})
    launcher = STATE / 'login.sh'
    script = str(Path(__file__).resolve())
    # macOS may deny launchd direct access to Documents. The regular local
    # startup command can also start this same singleton in the user's session.
    launcher.write_text('#!/bin/sh\n/usr/bin/head -c 1 ' + shlex.quote(script) +
                        ' >/dev/null 2>&1 || exit 0\nexec ' + shlex.join([sys.executable,script,'watch']) + '\n')
    launcher.chmod(0o700)
    conf = {'Label': LABEL, 'ProgramArguments': ['/bin/sh', str(launcher)], 'RunAtLoad': True,
            'StandardOutPath': str(STATE / 'sync.log'), 'StandardErrorPath': str(STATE / 'sync.log')}
    domain = 'gui/' + str(os.getuid())
    if subprocess.run(['launchctl', 'print', domain + '/' + LABEL], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(['launchctl', 'bootout', domain + '/' + LABEL], check=True)
    PLIST.write_bytes(plistlib.dumps(conf))
    subprocess.run(['launchctl', 'bootstrap', domain, str(PLIST)], check=True)
    start(args)
    print('Enabled', LABEL, 'with a 30-second scan interval.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['sync', 'install', 'start', 'watch', 'uninstall'])
    parser.add_argument('--host', default=os.getenv('ADS_SYNC_HOST'))
    parser.add_argument('--key', type=Path, default=Path('~/.ssh/ad_plugin_jdcloud_ed25519'))
    parser.add_argument('--check', action='store_true', help='Check inputs and build both local bundles without publishing')
    parser.add_argument('--force', action='store_true', help='Compare local state to the server even if local files did not change')
    args = parser.parse_args()
    if (args.action == 'install' or (args.action == 'sync' and not args.check)) and not args.host:
        parser.error('Set --host or ADS_SYNC_HOST to the deployment host')
    if args.action == 'sync':
        sync(args)
    elif args.action == 'watch':
        watch(args)
    elif args.action == 'start':
        start(args)
    elif args.action == 'install':
        install(args)
    else:
        (STATE / 'enabled').unlink(missing_ok=True)
        subprocess.run(['launchctl', 'bootout', 'gui/' + str(os.getuid()) + '/' + LABEL], check=False)
        PLIST.unlink(missing_ok=True)
