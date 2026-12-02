#!/usr/bin/env python3
"""Pinned ImageBuilder/SDK preparation; packaging is restricted to GitHub CI."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import kernel

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
LOCK = json.loads((HERE / 'inputs.lock.json').read_text(encoding='utf-8-sig'))


def run(*args, cwd=None, **kwargs):
    return subprocess.run([str(a) for a in args], cwd=cwd, check=True, **kwargs)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fetch(item, cache, offline=False):
    dest = cache / item['file']
    if not dest.exists():
        snapshot = HERE / item.get('snapshot', item['file'])
        if snapshot.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot, dest)
        elif offline:
            raise RuntimeError(f"Missing cached input: {dest}")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            partial = dest.with_name(dest.name + '.part')
            run('curl', '--fail', '--location', '--proto', '=https', '--tlsv1.2',
                '--retry', '3', '--output', partial, item['url'])
            partial.rename(dest)
    if digest(dest) != item['sha256']:
        raise RuntimeError(f"Hash mismatch: {dest}; refusing replacement/fallback")
    return dest


def extract(archive, dest, strip=False):
    dest.mkdir(parents=True, exist_ok=True)
    run('tar', '-xf', archive, '-C', dest, *(['--strip-components=1'] if strip else []))


def select_rootfs(directory):
    metadata = json.loads((directory / 'profiles.json').read_text())
    if metadata['target'] != 'armsr/armv8' or metadata['version_number'] != LOCK['openwrt']:
        raise RuntimeError('ImageBuilder output target/version does not match the lock')
    images = [image for image in metadata['profiles']['generic']['images']
              if image['type'] == 'rootfs' and image.get('filesystem') == 'targz']
    if len(images) != 1:
        raise RuntimeError(f'Expected one generic targz rootfs in profiles.json, found {len(images)}')
    rootfs = directory / images[0]['name']
    if digest(rootfs) != images[0]['sha256']:
        raise RuntimeError('Selected generic rootfs does not match its generated manifest')
    return rootfs


def verify_release(cache, work, offline):
    gpg = work / 'gnupg'
    gpg.mkdir(mode=0o700, exist_ok=True)
    run('gpg', '--homedir', gpg, '--batch', '--import', HERE / 'openwrt-build-gpg.asc')
    keys = subprocess.check_output(['gpg', '--homedir', str(gpg), '--with-colons', '--fingerprint'], text=True)
    if LOCK['gpg_fingerprint'] not in keys:
        raise RuntimeError('Unexpected OpenWrt release signing key')
    for name in ('sha256sums', 'sha256sums.asc'):
        if not (cache / name).exists():
            if offline:
                raise RuntimeError(f'Missing signed release manifest: {name}')
            run('curl', '--fail', '--location', '--proto', '=https', '--output', cache / name,
                'https://downloads.openwrt.org/releases/25.12.6/targets/armsr/armv8/' + name)
    result = subprocess.check_output(['gpg', '--homedir', str(gpg), '--batch', '--status-fd', '1',
                                     '--verify', str(cache / 'sha256sums.asc'), str(cache / 'sha256sums')], text=True)
    if not any(line.startswith('[GNUPG:] VALIDSIG ') and LOCK['gpg_fingerprint'] in line
               for line in result.splitlines()):
        raise RuntimeError('Release manifest not signed by pinned key')
    sums = dict((line.split()[1].lstrip('*'), line.split()[0])
                for line in (cache / 'sha256sums').read_text().splitlines())
    for asset in LOCK['assets'][:2]:
        if sums.get(asset['file']) != asset['sha256']:
            raise RuntimeError('Signed release manifest disagrees with reviewed lock')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=REPO / '.amp/in/cache')
    parser.add_argument('--work', type=Path, default=REPO / '.amp/in/build')
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    if not args.verify_only and (os.environ.get('GITHUB_ACTIONS') != 'true'
                                or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'):
        raise RuntimeError('Full build/loop-image packaging is permitted only on a GitHub-hosted runner')
    cache, work = args.cache.resolve(), args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    if args.offline:
        raise RuntimeError('Current official kernel identity requires online API checks; no offline build fallback')
    if LOCK['kernel_release'] != kernel.RELEASE:
        raise RuntimeError('Kernel version policy differs from the selected N1 release')
    assets = {a['file']: fetch(a, cache, args.offline) for a in LOCK['assets']
              if a['file'] != kernel.VERSION + '.tar.gz'}
    kernel_work = work / 'kernel'
    kernel.prepare_current(cache, kernel_work)
    boot = json.loads((HERE / 'boot-inputs.lock.json').read_text(encoding='utf-8-sig'))
    for item in boot:
        fetch(item, cache, args.offline)
    verify_release(cache, work, args.offline)
    if args.verify_only:
        print('PASS: pinned userspace/boot inputs, signed release manifest and current fixed-version N1 kernel')
        return
    ib = work / 'imagebuilder'
    sdk = work / 'sdk'
    if ib.exists() or sdk.exists():
        raise RuntimeError('Use a fresh build directory; do not reuse mutable SDK/ImageBuilder outputs')
    extract(assets[LOCK['assets'][0]['file']], ib, True)
    extract(assets[LOCK['assets'][1]['file']], sdk, True)
    run('make', '-s', '_check_keys', cwd=ib)
    key = ib / 'keys/local-private-key.pem'
    key.chmod(0o600)
    apk = ib / 'staging_dir/host/bin/apk'
    # Only OpenClash is rebuilt. NO_DEPS skips recursive compilation, not APK Depends.
    sources = work / 'sources'
    for feed in ('base', 'packages', 'luci'):
        extract(assets[f'sdk-feed-{feed}.tar.gz'], sources / feed, True)
    extract(assets['openclash-source.tar.gz'], sources / 'openclash', True)
    shutil.copytree(sources / 'openclash/luci-app-openclash', sdk / 'package/luci-app-openclash')
    run('patch', '--batch', '--fuzz=0', '-p1', '-i', HERE / 'openclash-offline-init.patch',
        cwd=sdk / 'package/luci-app-openclash')
    po = sources / 'luci/modules/luci-base/src'
    run('make', 'po2lmo', cwd=po)
    shutil.copy2(po / 'po2lmo', sdk / 'staging_dir/host/bin/po2lmo')
    (sdk / 'feeds.conf').write_text('')
    pack = sdk / 'include/package-pack.mk'
    original = pack.read_text()
    marker = '$(FAKEROOT) $(STAGING_DIR_HOST)/bin/apk mkpkg '
    if original.count(marker) != 1:
        raise RuntimeError('SDK signing hook drifted')
    pack.write_text(original.replace(marker, marker + f'--sign-key "{key}" '))
    (sdk / '.config').write_text('# CONFIG_ALL is not set\n# CONFIG_ALL_KMODS is not set\n'
                               '# CONFIG_ALL_NONSHARED is not set\n'
                               'CONFIG_PACKAGE_luci-app-openclash=m\nCONFIG_SIGNED_PACKAGES=y\n')
    run('make', 'defconfig', cwd=sdk)
    run('make', 'package/luci-app-openclash/compile', 'NO_DEPS=1', 'V=s', '-j2', cwd=sdk)
    built = sdk / 'bin/packages/aarch64_generic/base/luci-app-openclash-0.48.002.apk'
    run(apk, '--keys-dir', ib / 'keys', 'verify', built)
    indexes = json.loads((HERE / 'official-indexes.lock.json').read_text(encoding='utf-8-sig'))
    local_repos = {}
    for item in indexes:
        index = fetch(item, cache, args.offline)
        run(apk, '--keys-dir', ib / 'keys', 'verify', index)
        local_repos[item['url'].rsplit('/', 1)[0]] = index.parent
    official = json.loads((HERE / 'official-apks.lock.json').read_text(encoding='utf-8-sig'))
    for item in official:
        file = fetch(item, cache, args.offline)
        directory = local_repos[item['url'].rsplit('/', 1)[0]]
        shutil.copy2(file, directory / (item['name'] + '-' + item['version'] + '.apk'))
    shutil.copy2(built, ib / 'packages' / built.name)
    # Official APK payloads need not carry individual signatures: retain their
    # ORIGINAL signed indexes, so apk verifies the indexed content during install.
    # These local-only mirrors contain only the exact, SHA-256-locked payloads.
    (ib / 'repositories').write_text(str(ib / 'packages/packages.adb') + '\n' +
                                   ''.join(str(p / 'packages.adb') + '\n' for p in local_repos.values()))
    if 'CONFIG_SIGNATURE_CHECK=y' not in (ib / '.config').read_text():
        raise RuntimeError('ImageBuilder signature checking must remain enabled')
    # This is the official mkndx-only exception, never an installation option.
    run(apk, '--keys-dir', ib / 'keys', 'mkndx', '--allow-untrusted', '--sign-key', key,
        '--output', ib / 'packages/packages.adb', *sorted((ib / 'packages').glob('*.apk')))
    run(apk, '--keys-dir', ib / 'keys', 'verify', ib / 'packages/packages.adb')
    config = (ib / '.config').read_text()
    for option in ('TARGET_ROOTFS_EXT4FS', 'TARGET_ROOTFS_SQUASHFS', 'TARGET_IMAGES_GZIP'):
        config = config.replace(f'CONFIG_{option}=y', f'# CONFIG_{option} is not set')
    (ib / '.config').write_text(config + '\nCONFIG_TARGET_ROOTFS_TARGZ=y\n')
    packages = [line.strip() for line in (HERE / 'packages.txt').read_text().splitlines()
                if line.strip() and not line.startswith('#')]
    profile = next(s.split(':=', 1)[1] for s in (ib / '.profiles.mk').read_text().splitlines()
                   if s.startswith('DEVICE_generic_PACKAGES:='))
    selection = ' '.join(['-' + p for p in profile.split()] + packages)
    # All packages are already authenticated local inputs. Target initialization
    # must not download subscriptions, cores or other unreviewed build inputs.
    # fakeroot uses loopback IPC; this namespace has no external interfaces.
    run('sudo', 'unshare', '--net', '--', 'sh', '-ec',
        'ip link set lo up; exec "$@"', 'n1-offline-imagebuilder',
        'setpriv', '--reuid', os.getuid(),
        '--regid', os.getgid(), '--clear-groups', 'make', 'image',
        'PROFILE=generic', 'PACKAGES=' + selection,
        'DISABLED_SERVICES=openclash tailscale', cwd=ib)
    rootfs = select_rootfs(ib / 'bin/targets/armsr/armv8')
    output = REPO / 'openwrt-armsr'
    output.mkdir(exist_ok=True)
    shutil.copy2(rootfs, output / rootfs.name)
    shutil.copytree(kernel_work / kernel.VERSION, REPO / 'make-openwrt/kernel/stable' / kernel.VERSION)
    stage = work / 'pack'
    for path in ('common/etc/config', 'common/sbin', 'platform/amlogic/bootfs', 'different', 'uboot/amlogic/overload', 'uboot/amlogic/bootloader'):
        (stage / path).mkdir(parents=True, exist_ok=True)
    (stage / 'provenance').mkdir(exist_ok=True)
    shutil.copy2(kernel_work / 'kernel-build.json', stage / 'provenance/kernel-build.json')
    shutil.copy2(ib / 'keys/local-public-key.pem', stage / 'provenance/openclash-build-public.pem')
    (stage / 'provenance/userspace-build.json').write_text(json.dumps({
        'checkout': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
        'openclash_apk_sha256': digest(built),
        'openclash_offline_init_patch_sha256': digest(HERE / 'openclash-offline-init.patch'),
        'rootfs_profile': 'generic', 'rootfs_archive': rootfs.name, 'rootfs_sha256': digest(rootfs),
        'package_signature': 'ephemeral local build key; not an upstream author signature'
    }, indent=2) + '\n')
    upstream = REPO / 'make-openwrt/openwrt-files/common-files'
    for path in ('sbin/kmod', 'etc/fstab', 'etc/config/fstab'):
        shutil.copy2(upstream / path, stage / 'common' / path)
    for item in boot:
        dest = stage / 'platform/amlogic' / item['file'] if item['file'].startswith('bootfs/') else stage / 'uboot/amlogic/overload' / item['file']
        if item['file'].startswith('bootloader/'):
            dest = stage / 'uboot/amlogic' / item['file']
        shutil.copy2(cache / item['file'], dest)
    with gzip.open(assets['mihomo-linux-arm64-v1.19.34.gz'], 'rb') as f:
        core = stage / 'mihomo'
        with core.open('wb') as out:
            shutil.copyfileobj(f, out)
    core.chmod(0o755)
    env = dict(os.environ, N1_STABLE='1', N1_STAGE=str(stage))
    run('sudo', '--preserve-env=N1_STABLE,N1_STAGE,GITHUB_ACTIONS,GITHUB_WORKSPACE,RUNNER_ENVIRONMENT,N1_SSH_PUBLIC_KEY',
        'unshare', '--net', '--', 'bash', './remake', '-b', 's905d', '-k', '6.12.120', '-a', 'false', cwd=REPO, env=env)
    artifacts = REPO / 'out/n1-stable'
    artifacts.mkdir(parents=True, exist_ok=True)
    images = list((REPO / 'openwrt/out').glob('*.img.gz'))
    if len(images) != 1:
        raise RuntimeError('Expected exactly one N1 image')
    for path in [*images, *(stage / 'provenance').iterdir()]:
        shutil.copy2(path, artifacts / path.name)
    files = sorted(p for p in artifacts.iterdir() if p.is_file())
    (artifacts / 'sha256sums').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in files))
    print('Image packaging finished; N1 boot and network behavior remain unverified')


if __name__ == '__main__':
    main()
