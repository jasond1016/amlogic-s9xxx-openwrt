#!/usr/bin/env python3
"""Authenticate current N1 official APK inputs; separately review baseline refreshes."""
import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

import build
import kernel

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

# Feed locations are policy, not something a signed index may redirect/expand.
OFFICIAL_FEEDS = (
    'targets/armsr/armv8/packages',
    'packages/aarch64_generic/base',
    'targets/armsr/armv8/kmods/6.12.112-1-67e205f26d0458c4d12f1fd315216398',
    'packages/aarch64_generic/luci',
    'packages/aarch64_generic/packages',
)


def check_feeds(indexes):
    expected = [f'https://downloads.openwrt.org/releases/{build.LOCK["openwrt"]}/{p}/packages.adb'
                for p in OFFICIAL_FEEDS]
    if ([p['url'] for p in indexes] != expected
            or [p['file'] for p in indexes] != [f'indexes/{i}/packages.adb' for i in range(5)]):
        raise RuntimeError('Official feeds differ from the approved release/target/architecture policy')


def confirm_indexes(indexes, profile, feed_dir):
    """Reject feed movement while acquiring the selected closure; never retry/mix sets."""
    with tempfile.TemporaryDirectory(dir=profile) as temporary:
        for i, item in enumerate(indexes):
            path = Path(temporary) / str(i)
            if feed_dir:
                shutil.copy2(feed_dir / item['file'], path)
            else:
                download(item['url'], path)
            if sha(path) != item['sha256']:
                raise RuntimeError('Official index changed during acquisition: ' + item['url'])


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def command(*args):
    result = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f'{args[0]} {args[1]} failed ({result.returncode}): '
                           + result.stderr.strip() + result.stdout.strip())
    return result.stdout


def download(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    command('curl', '--fail', '--location', '--proto', '=https', '--tlsv1.2',
            '--connect-timeout', '20', '--max-time', '180',
            '--retry', '2', '--output', path, url)


def verify_payload(path, metadata, indexed_hash):
    """Authenticate ADB metadata, then every data block, against a signed index."""
    data = path.read_bytes()
    if data[:4] == b'ADBd':
        decoder = zlib.decompressobj(-15)
        raw = decoder.decompress(data[4:]) + decoder.flush()
        if not decoder.eof or decoder.unused_data:
            raise RuntimeError(f'Invalid compressed ADB: {path.name}')
    else:
        raw = data
    if raw[:8] != b'ADB.pckg':
        raise RuntimeError(f'Unsupported APK format: {path.name}')
    expected = {}
    for directory, entry in enumerate(metadata.get('paths', []), 1):
        for number, file in enumerate(entry.get('files', []), 1):
            if 'hash' in file:
                if file['size'] == 0:
                    # APK v3 omits data blocks for empty regular files.
                    if file['hash'] != hashlib.sha256(b'').hexdigest():
                        raise RuntimeError(f'Empty-file hash mismatch: {path.name}')
                else:
                    expected[(directory, number)] = (file['size'], file['hash'])
    offset, seen, metadatas = 8, set(), 0
    while offset < len(raw):
        if offset + 4 > len(raw):
            raise RuntimeError(f'Truncated ADB: {path.name}')
        header = struct.unpack_from('<I', raw, offset)[0]
        size, kind = header & 0x3fffffff, header >> 30
        if size < 4 or offset + size > len(raw):
            raise RuntimeError(f'Invalid ADB block: {path.name}')
        block = raw[offset + 4:offset + size]
        if kind == 0:
            metadatas += 1
            if hashlib.sha256(block).hexdigest() != indexed_hash:
                raise RuntimeError(f'Indexed metadata hash mismatch: {path.name}')
        elif kind == 2:
            if len(block) < 8:
                raise RuntimeError(f'Truncated data block: {path.name}')
            key = struct.unpack_from('<II', block)
            value = (len(block) - 8, hashlib.sha256(block[8:]).hexdigest())
            if key in seen or expected.get(key) != value:
                raise RuntimeError(f'Payload hash/length mismatch: {path.name}')
            seen.add(key)
        elif kind != 1:
            raise RuntimeError(f'Unsupported ADB block: {path.name}')
        offset += (size + 7) & ~7
    if metadatas != 1 or seen != set(expected):
        raise RuntimeError(f'Missing ADB metadata/data blocks: {path.name}')


def classify(old, new):
    if old is None:
        return 'added'
    if new is None:
        return 'missing'
    if old['version'] != new['version']:
        return 'version-changed'
    return 'unchanged' if old['sha256'] == new['sha256'] else 'same-version-content-changed'


def metadata_changes(old, new):
    changes = {}
    for key in ('depends', 'provides', 'install-if'):
        before, after = old['info'].get(key, []), new['info'].get(key, [])
        if before != after:
            changes[key] = {'old': before, 'new': after}
    for key in ('scripts', 'triggers'):
        if old.get(key) != new.get(key):
            changes[key] = {'old': old.get(key), 'new': new.get(key)}
    return changes


def fingerprint():
    # Include the code and policy inputs that validation uses, not just the locks.
    paths = [*HERE.glob('*.py'), *HERE.glob('*.lock.json'), HERE / 'packages.txt',
             *HERE.glob('*.patch'), *HERE.glob('indexes/*/packages.adb')]
    paths += [p for p in (REPO / 'make-openwrt/openwrt-files/common-files').rglob('*')
              if p.is_file() and not p.is_symlink()]
    return {str(p.relative_to(REPO)): sha(p) for p in sorted(paths)}


def world_selection(baseline):
    selected = {line.strip() for line in baseline.read_text().splitlines() if line.strip()}
    for line in (HERE / 'packages.txt').read_text().splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        name = line.lstrip('-')
        if line.startswith('-'):
            selected = {p for p in selected if re.split(r'[=<>~]', p)[0] != name}
        elif not any(re.split(r'[=<>~]', p)[0] == name for p in selected):
            selected.add(name)
    return sorted(selected)


def apk_base(apk, root, keys, repositories):
    return [apk, '--root', root, '--arch', 'aarch64_generic', '--keys-dir', keys,
            '--repositories-file', repositories, '--no-network', '--no-cache']


def new_root(path):
    path.mkdir()
    (path / 'tmp').mkdir()
    (path / 'var').symlink_to('tmp')


def solve(apk, root, keys, repositories, world):
    base = apk_base(apk, root, keys, repositories)
    command(*base, 'add', '--initdb', '--usermode', '--no-scripts')
    # query --recursive silently omits unknown constraints and can exit zero.
    # A simulated add must accept the entire world before querying its closure.
    command(*base, 'add', '--simulate', '--no-scripts', *world)
    return json.loads(command(*base, 'query', '--recursive', '--from', 'repositories',
                              '--format', 'json', *world))


def prepare_host(ib, cache, work):
    """Use only the host apk and public key from the hash-locked ImageBuilder."""
    item = build.LOCK['assets'][0]
    archive = build.fetch(item, cache, offline=True)
    apk = ib / 'staging_dir/host/bin/apk'
    key = ib / 'keys/openwrt-25.12.pem'
    zstd = ib / 'staging_dir/host/bin/zstd'
    for relative, actual in [('staging_dir/host/bin/apk', apk), ('keys/openwrt-25.12.pem', key)]:
        result = subprocess.run(['tar', '--use-compress-program', str(zstd), '-xOf',
                                 str(archive), archive.name.removesuffix('.tar.zst') + '/' + relative],
                                capture_output=True, check=True)
        if hashlib.sha256(result.stdout).hexdigest() != sha(actual):
            raise RuntimeError(f'ImageBuilder tool/public key mismatch: {relative}')
    keys = work / 'official-keys'
    keys.mkdir()
    shutil.copy2(key, keys / key.name)
    return apk, keys


def audit(args, work, *, current=False):
    before = fingerprint()
    profile = work / 'profile'
    shutil.copytree(HERE, profile)
    apk, official_keys = prepare_host(args.imagebuilder, args.cache, work)
    keys = work / 'keys'
    shutil.copytree(official_keys, keys)
    # Copy only the supplied PUBLIC key, never the ImageBuilder keys directory.
    public = args.local_public_key.read_bytes()
    if b'PRIVATE KEY' in public or b'PUBLIC KEY' not in public:
        raise RuntimeError('Supply the local repository PUBLIC key only')
    (keys / 'local-public.pem').write_bytes(public)
    repos, inventories, index_locks = [], [], []
    local = work / 'local'
    local.mkdir()
    shutil.copy2(args.local_repo / 'packages.adb', local / 'packages.adb')
    command(apk, '--keys-dir', keys, 'verify', local / 'packages.adb')
    local_entries = load_dump(apk, local / 'packages.adb')['packages']
    local_names = {'base-files', 'libc', 'kernel', 'luci-app-openclash'}
    if 'luci-app-amlogic' in world_selection(args.world):
        local_names |= {'luci-app-amlogic', 'luci-i18n-amlogic-zh-cn'}
    if {p['name'] for p in local_entries} != local_names:
        raise RuntimeError('Expected bundled inputs and exactly the selected pinned local applications')
    for entry in local_entries:
        path = local / f"{entry['name']}-{entry['version']}.apk"
        shutil.copy2(args.local_repo / path.name, path)
        verify_payload(path, load_dump(apk, path), entry['hashes'])
    repos.append(local / 'packages.adb')
    inventories.append((None, local_entries))
    old_indexes = load(HERE / 'official-indexes.lock.json')
    check_feeds(old_indexes)
    baseline_entries = {}
    for item in old_indexes:
        original = HERE / item['file']
        if sha(original) != item['sha256']:
            raise RuntimeError(f'Locked index hash mismatch: {item["file"]}')
        command(apk, '--keys-dir', official_keys, 'verify', original)
        for entry in load_dump(apk, original)['packages']:
            baseline_entries[(item['url'].rsplit('/', 1)[0], entry['name'], entry['version'])] = entry
        dest = profile / item['file']
        if args.feed_dir:
            shutil.copy2(args.feed_dir / item['file'], dest)
        else:
            download(item['url'], dest)
        command(apk, '--keys-dir', official_keys, 'verify', dest)
        index_locks.append(dict(item, sha256=sha(dest)))
        inventories.append((item, load_dump(apk, dest)['packages']))
        repos.append(dest)
    repositories = work / 'repositories'
    repositories.write_text(''.join(str(p) + '\n' for p in repos))
    world = world_selection(args.world)
    root = work / 'solver'
    new_root(root)
    selected = solve(apk, root, keys, repositories, world)
    shutil.rmtree(root)
    excluded = {p[1:] for p in (HERE / 'packages.txt').read_text().splitlines()
                if p.startswith('-')}
    unexpected = excluded & {p['name'] for p in selected}
    if unexpected:
        raise RuntimeError('Excluded applications returned through dependencies: ' + ', '.join(sorted(unexpected)))
    old = {p['name']: p for p in load(HERE / 'official-apks.lock.json')}
    selected_official = []
    for package in selected:
        if package.get('arch') not in ('aarch64_generic', 'all', 'noarch'):
            raise RuntimeError('Solver selected a package for another architecture: ' + package['name'])
        matches = [(index, e) for index, entries in inventories for e in entries
                   if (e['name'], e['version']) == (package['name'], package['version'])]
        if not matches:
            raise RuntimeError('Solver selected a package absent from authenticated indexes')
        if len({e['hashes'] for _, e in matches}) != 1:
            raise RuntimeError('Ambiguous same-version package across authenticated indexes: ' + package['name'])
        index, entry = matches[0]  # Same local-first repository order as build.py.
        if package['name'] in local_names and index is not None:
            raise RuntimeError('Official feed replaced a pinned local input: ' + package['name'])
        if index is not None:
            selected_official.append((index, entry))
    blockers = []

    def inspect(pair):
        index, entry = pair
        name, version = entry['name'], entry['version']
        filename = f'{name}-{version}.apk'
        dest = profile / index['file'].rsplit('/', 1)[0] / filename
        try:
            if args.feed_dir:
                # Explicit offline replay; never silently substitute for a failed download.
                cached = args.cache / f"{name}-{version}.{entry['hashes'][:8]}.apk"
                shutil.copy2(cached, dest)
            else:
                download(index['url'].rsplit('/', 1)[0] + '/' + filename, dest)
            metadata = load_dump(apk, dest)
            if dest.stat().st_size != entry['file-size']:
                raise RuntimeError('Indexed package size mismatch')
            verify_payload(dest, metadata, entry['hashes'])
        except (RuntimeError, OSError) as error:
            missing = isinstance(error, FileNotFoundError) or '404' in str(error)
            return None, {'name': name, 'category': 'missing' if missing else 'verification-failed',
                          'error': str(error), 'changes': {}}
        new = {'name': name, 'version': version,
               'file': f"{name}-{version}.{entry['hashes'][:8]}.apk",
               'url': index['url'].rsplit('/', 1)[0] + '/' + filename, 'sha256': sha(dest)}
        previous = old.get(name)
        row = {'name': name, 'category': classify(previous, new),
               'old': previous, 'new': new, 'changes': {}}
        save(work / 'metadata' / (name + '-new.json'), metadata)
        if previous and not current:
            try:
                baseline = dest if previous['sha256'] == new['sha256'] else build.fetch(previous, args.cache, offline=True)
                old_meta = load_dump(apk, baseline)
                old_entry = baseline_entries[(previous['url'].rsplit('/', 1)[0], name, previous['version'])]
                verify_payload(baseline, old_meta, old_entry['hashes'])
                row['changes'] = metadata_changes(old_meta, metadata)
                save(work / 'metadata' / (name + '-old.json'), old_meta)
            except (RuntimeError, OSError, KeyError) as error:
                row['comparison_error'] = str(error)
        if not current and name.startswith('kmod-') and row['category'] != 'unchanged':
            row['kernel_review_required'] = True
        return new, row

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(inspect, selected_official))
    order = {name: i for i, name in enumerate(old)}
    packages = sorted([p for p, _ in results if p],
                      key=lambda p: (order.get(p['name'], len(old)), p['name']))
    rows = sorted([row for _, row in results], key=lambda p: p['name'])
    selected_names = {p['name'] for _, p in selected_official}
    available_names = {p['name'] for _, entries in inventories for p in entries}
    for name in sorted(set(old) - selected_names):
        rows.append({'name': name, 'category': 'removed' if current or name in available_names else 'missing',
                     'old': old[name], 'changes': {}})
    for row in rows:
        if row['category'] in ('missing', 'verification-failed') or row.get('comparison_error') or row.get('kernel_review_required'):
            blockers.append(row['name'] + ': ' + (row.get('error') or row.get('comparison_error') or 'separate kernel review required'))
    save(profile / 'official-apks.lock.json', packages)
    save(profile / 'official-indexes.lock.json', index_locks)
    if current:
        confirm_indexes(index_locks, profile, args.feed_dir)
    if fingerprint() != before:
        raise RuntimeError('Source changed during check; repeat with a fresh work directory')
    frozen = {str(p.relative_to(work)): sha(p) for p in sorted(work.rglob('*')) if p.is_file()}
    report = {'schema': 1, 'mode': 'current-build-inputs' if current else 'check', 'source': before, 'files': frozen,
              'cache': str(args.cache), 'apk': str(apk), 'world': world,
              'selected': {p['name']: p['version'] for p in selected},
              'indexes': index_locks, 'official_inputs': packages,
              'local_inputs': {p.name: sha(p) for p in sorted(local.iterdir())},
              'source_kind': 'offline-replay' if args.feed_dir else 'current-official-URLs',
              'packages': rows, 'summary': dict(Counter(row['category'] for row in rows)),
              'official_packages': len(packages), 'closure_packages': len(selected),
              'blockers': blockers, 'limitations': ['No target scripts or ARM execution',
                  'Authentication does not establish target runtime compatibility',
                  'No complete image, boot or traffic validation']}
    save(work / 'review.json', report)
    lines = ['# N1 userspace review', '', 'Check only: repository locks/indexes were not modified.', '',
             f"Source: {report['source_kind']}; official packages: {len(packages)}; closure: {len(selected)}.", '',
             *[f'- {name}: {count}' for name, count in sorted(report['summary'].items())], '',
             '## Baseline differences' if current else '## Changes requiring review', '']
    for row in rows:
        if row['category'] != 'unchanged' or row['changes']:
            changes = 'not compared in current selection' if current else ', '.join(row.get('changes', {})) or 'none'
            lines.append(f"- {row['name']}: {row['category']}; metadata changes: {changes}")
    lines += ['', '## Blockers', '', *(('- ' + b) for b in blockers)]
    (work / 'review.md').write_text('\n'.join(lines) + '\n')
    return report


def load_dump(apk, path):
    return json.loads(command(apk, 'adbdump', '--format', 'json', path))


def verify_candidate(work, report):
    if report['schema'] != 1 or report['source'] != fingerprint():
        raise RuntimeError('Reviewed source inputs changed; run check again')
    if report['blockers']:
        raise RuntimeError('Review has blockers; no installation: ' + '; '.join(report['blockers']))
    for name, digest in report['files'].items():
        path = (work / name).resolve()
        if not path.is_relative_to(work) or sha(path) != digest:
            raise RuntimeError('Reviewed candidate changed: ' + name)
    return report


def verify_review(work, approved, accept_versions, accept_metadata):
    path = work / 'review.json'
    if not approved or approved != sha(path):
        raise RuntimeError('Refresh requires --approve-report with the explicitly user-approved review.json SHA-256')
    report = load(path)
    if report.get('mode', 'check') != 'check':
        raise RuntimeError('Baseline refresh requires a separate comparison review, not build input selection')
    verify_candidate(work, report)
    if any(row['category'] == 'version-changed' for row in report['packages']) and not accept_versions:
        raise RuntimeError('Version changes require separate explicit user acceptance: --accept-version-changes')
    if any(row['category'] in ('added', 'removed') or row.get('changes') for row in report['packages']) and not accept_metadata:
        raise RuntimeError('Dependency/closure/scripts changes require explicit user acceptance: --accept-metadata-changes')
    return report


def check_installed(root, report):
    installed = {}
    for record in (root / 'lib/apk/db/installed').read_text().split('\n\n'):
        fields = dict(line.split(':', 1) for line in record.splitlines() if ':' in line)
        if 'P' in fields:
            installed[fields['P']] = fields['V']
    if installed != report['selected']:
        raise RuntimeError('Installed dependency closure/versions differ from authenticated selection')
    return installed


def validate(work, report):
    """Install authenticated closure without scripts, then run the real finalizer."""
    apk = Path(report['apk'])
    cache, profile, keys = Path(report['cache']), work / 'profile', work / 'keys'
    # Recheck external executable identity before using it after human review.
    with tempfile.TemporaryDirectory(dir=work) as d:
        _, official_keys = prepare_host(apk.parents[3], cache, Path(d))
        for path in profile.glob('indexes/*/packages.adb'):
            command(apk, '--keys-dir', official_keys, 'verify', path)
    repositories = work / 'repositories'
    command(apk, '--keys-dir', keys, 'verify', work / 'local/packages.adb')
    with tempfile.TemporaryDirectory(prefix='validation-', dir=work) as temporary:
        folder = Path(temporary)
        root, boot, stage = folder / 'root', folder / 'boot', folder / 'stage'
        new_root(root)
        boot.mkdir()
        stage.mkdir()
        log = command(*apk_base(apk, root, keys, repositories), 'add', '--initdb',
                      '--usermode', '--no-scripts', *report['world'])
        (work / 'strict-install.log').write_text(log)
        installed = check_installed(root, report)
        for entry in load(profile / 'official-apks.lock.json'):
            if installed.get(entry['name']) != entry['version']:
                raise RuntimeError('Installed version differs from candidate: ' + entry['name'])
        if len(installed) != report['closure_packages']:
            raise RuntimeError('Installed dependency closure differs from review')
        kernel_item = next(a for a in build.LOCK['assets'] if a['file'] == build.LOCK['kernel_release'].removesuffix('-ophub') + '.tar.gz')
        release = build.LOCK['kernel_release']
        shutil.rmtree(root / 'lib/modules')
        # Userspace refresh remains offline and explicitly reviewed. Its audited
        # baseline is NOT presented as the current official kernel build policy.
        kernel_work = folder / 'kernel'
        kernel_record = kernel.inspect_archive(build.fetch(kernel_item, cache, offline=True), kernel_work)
        kernel_record['policy'] = 'offline pinned baseline for userspace validation only'
        shutil.copytree(kernel_work / 'payload/root/lib/modules', root / 'lib/modules')
        shutil.copytree(kernel_work / 'payload/boot', boot, dirs_exist_ok=True)
        save(stage / 'provenance/kernel-build.json', kernel_record)
        boot_item = next(p for p in load(HERE / 'boot-inputs.lock.json') if p['file'] == 'bootfs/uEnv.txt')
        shutil.copy2(build.fetch(boot_item, cache, offline=True), boot / 'uEnv.txt')
        build.stage_common(stage)
        shutil.copytree(stage / 'common', root, dirs_exist_ok=True, symlinks=True)
        # Model only remake's file setup. Never run its mount/partition/target code.
        (root / 'root/.todo_rootfs_resize').write_text('yes\n')
        (root / 'etc/rc.local').write_text('bash /etc/custom_service/start_service.sh &\nexit 0\n')
        (root / 'etc/flippy-openwrt-release').write_text("PLATFORM='amlogic'\nBOARD='s905d'\nMODEL_ID='101'\n")
        (root / 'etc/apk/repositories.d').mkdir(parents=True, exist_ok=True)
        links = root / 'etc/rc.d'
        links.mkdir(exist_ok=True)
        for service, priority in [('sysntpd', '19'), ('dropbear', '50'), ('openclash', '99'), ('tailscale', '80'), ('odhcpd', '35')]:
            (links / ('S' + priority + service)).symlink_to('../init.d/' + service)
        dns_init = (root / 'etc/init.d/dnsmasq').read_text()
        if not re.search(r'^START=19$', dns_init, re.M) or re.search(r'^STOP=', dns_init, re.M):
            raise RuntimeError('dnsmasq init START/STOP changed; review finalizer service policy')
        core = next(a for a in build.LOCK['assets'] if a['file'].startswith('mihomo-'))
        with gzip.open(build.fetch(core, cache, offline=True), 'rb') as source, (stage / 'mihomo').open('wb') as target:
            shutil.copyfileobj(source, target)
        os.environ['N1_SSH_PUBLIC_KEY'] = 'ssh-ed25519 ' + base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes(range(32))).decode()
        spec = importlib.util.spec_from_file_location('candidate_finalizer', profile / 'finalize.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        boot_hashes = {str(p.relative_to(boot)): sha(p) for p in
                       (boot / 'zImage', boot / 'uInitrd', boot / 'dtb/amlogic/meson-gxl-s905d-phicomm-n1.dtb')}
        module.finalize(root, boot, '00000000-0000-0000-0000-000000000001', stage)
        record = load(root / 'usr/share/n1-build/final-image.json')
        if record['payload_sha256'] != boot_hashes:
            raise RuntimeError('Finalizer changed locked boot payloads')
        if len(list((root / 'lib/modules' / release).rglob('*.ko'))) != len(kernel_record['full_modules']):
            raise RuntimeError('Final module tree differs from authenticated archive')
        save(work / 'validation.json', {'installed_packages': len(installed), 'finalizer': record,
              'limitations': 'Representative boot/service links; no target scripts/ARM execution, full image or N1 test'})
    command(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', HERE, '-p', 'test_*.py')


def apply_refresh(work, source):
    if source != fingerprint():
        raise RuntimeError('Source changed during validation; no refresh')
    paths = ['official-apks.lock.json', 'official-indexes.lock.json']
    paths += [p['file'] for p in load(work / 'profile/official-indexes.lock.json')]
    backups = {name: (HERE / name).read_bytes() for name in paths}
    try:
        for name in paths:
            dest = HERE / name
            temporary = dest.with_name(dest.name + '.refresh-tmp')
            temporary.write_bytes((work / 'profile' / name).read_bytes())
            os.replace(temporary, dest)
    except BaseException:
        for name, data in backups.items():
            (HERE / name).write_bytes(data)
        raise
    finally:
        for name in paths:
            (HERE / name).with_name(Path(name).name + '.refresh-tmp').unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh', type=Path, help='review work directory; requires explicit user approval')
    parser.add_argument('--current', action='store_true',
                        help='select current authenticated build inputs without historical payload approval; no lock writes')
    parser.add_argument('--approve-report', help='SHA-256 of the exact user-approved review.json')
    parser.add_argument('--accept-version-changes', action='store_true')
    parser.add_argument('--accept-metadata-changes', action='store_true')
    parser.add_argument('--imagebuilder', type=Path, help='existing pinned, extracted Linux ImageBuilder')
    parser.add_argument('--cache', type=Path, help='existing hash-locked inputs and old APK cache')
    parser.add_argument('--local-repo', type=Path, help='existing signed bundled inputs and OpenClash repository')
    parser.add_argument('--local-public-key', type=Path)
    parser.add_argument('--world', type=Path, help='audited pre-kernel-swap etc/apk/world, amended by packages.txt')
    parser.add_argument('--work', type=Path, help='new disposable work directory under .amp/in')
    parser.add_argument('--feed-dir', type=Path, help='explicit offline replay: indexes/0..4 and exact APKs in --cache')
    args = parser.parse_args(argv)
    if args.refresh:
        if args.current:
            parser.error('--current cannot refresh repository baselines')
        work = args.refresh.resolve()
        report = verify_review(work, args.approve_report, args.accept_version_changes, args.accept_metadata_changes)
        validate(work, report)
        verify_review(work, args.approve_report, args.accept_version_changes, args.accept_metadata_changes)
        apply_refresh(work, report['source'])
        print('PASS: approved APK/index locks refreshed together; no commit, push, workflow or N1 operation')
        return 0
    if args.approve_report or args.accept_version_changes or args.accept_metadata_changes:
        parser.error('Approval flags require --refresh; check mode never accepts updates')
    for name in ('imagebuilder', 'cache', 'local_repo', 'local_public_key', 'world'):
        value = getattr(args, name)
        if value is None:
            parser.error('--' + name.replace('_', '-') + ' is required for check')
        setattr(args, name, value.resolve())
    scratch = REPO / '.amp/in'
    scratch.mkdir(parents=True, exist_ok=True)
    work = args.work.resolve() if args.work else Path(tempfile.mkdtemp(prefix='userspace-review-', dir=scratch))
    if not work.is_relative_to(scratch.resolve()):
        parser.error('--work must be a new directory under repository .amp/in')
    if args.work:
        work.mkdir(exist_ok=False, parents=True)
    try:
        report = audit(args, work, current=True) if args.current else audit(args, work)
    except Exception as error:
        save(work / 'failure.json', {'mode': 'check', 'error': str(error), 'locks_modified': False})
        raise
    print('CHECK ONLY:', json.dumps(report['summary'], sort_keys=True))
    print('Review:', work / 'review.md')
    print('Review JSON SHA-256:', sha(work / 'review.json'))
    print('No repository locks changed. ' + ('Current build inputs selected; not a baseline refresh approval.'
          if args.current else 'Review payload differences before asking to refresh.'))
    return 1 if report['blockers'] else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print('ERROR:', error, file=sys.stderr)
        sys.exit(1)
