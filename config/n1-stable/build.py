#!/usr/bin/env python3
"""Pinned SDK/source preparation and current official APKs; manual GitHub CI packaging."""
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


def select_userspace(ib, cache, work, selection):
    # Import here: userspace also reuses this module's pinned-input verification.
    import userspace

    work.mkdir()
    fragment = work / 'world.mk'
    fragment.write_text("_n1_world:\n\t@printf '%s\\n' $(BUILD_PACKAGES)\n")
    world = work / 'world'
    world.write_text(subprocess.check_output([
        'make', '-s', '--no-print-directory', '-f', 'Makefile', '-f', str(fragment),
        '_n1_world', 'USER_PROFILE=DEVICE_generic', 'USER_PACKAGES=' + selection], cwd=ib, text=True))
    report = userspace.audit(argparse.Namespace(
        imagebuilder=ib, cache=cache, local_repo=ib / 'packages',
        local_public_key=ib / 'keys/local-public-key.pem', world=world, feed_dir=None), work, current=True)
    userspace.verify_candidate(work, report)
    # No remote repositories or historical APK fetches remain in ImageBuilder.
    (ib / 'repositories').write_text((work / 'repositories').read_text())
    return report


def prepare_packages(ib, sdk, assets, work):
    """Build the two pinned application packages only, never an image or target code."""
    key = ib / 'keys/local-private-key.pem'
    apk = ib / 'staging_dir/host/bin/apk'
    sources = work / 'sources'
    for feed in ('base', 'packages', 'luci'):
        extract(assets[f'sdk-feed-{feed}.tar.gz'], sources / feed, True)
    for name in ('openclash', 'amlogic'):
        extract(assets[name + '-source.tar.gz'], sources / name, True)
        package = 'luci-app-' + name
        shutil.copytree(sources / name / package, sdk / 'package' / package)
        patch = 'openclash-offline-init.patch' if name == 'openclash' else 'amlogic-no-docker.patch'
        run('patch', '--batch', '--fuzz=0', '-p1', '-i', HERE / patch, cwd=sdk / 'package' / package)
    po = sources / 'luci/modules/luci-base/src'
    run('make', 'po2lmo', cwd=po)
    shutil.copy2(po / 'po2lmo', sdk / 'staging_dir/host/bin/po2lmo')
    (sdk / 'feeds').mkdir(exist_ok=True)
    (sdk / 'feeds/luci').symlink_to(sources / 'luci', target_is_directory=True)
    (sdk / 'feeds.conf').write_text('')
    pack = sdk / 'include/package-pack.mk'
    original = pack.read_text()
    marker = '$(FAKEROOT) $(STAGING_DIR_HOST)/bin/apk mkpkg '
    if original.count(marker) != 1:
        raise RuntimeError('SDK signing hook drifted')
    pack.write_text(original.replace(marker, marker + f'--sign-key "{key}" '))
    (sdk / '.config').write_text('# CONFIG_ALL is not set\n# CONFIG_ALL_KMODS is not set\n'
                               '# CONFIG_ALL_NONSHARED is not set\n'
                               'CONFIG_PACKAGE_luci-app-amlogic=m\n'
                               'CONFIG_PACKAGE_luci-app-openclash=m\nCONFIG_SIGNED_PACKAGES=y\n')
    run('make', 'defconfig', cwd=sdk)
    for name in ('openclash', 'amlogic'):
        # SDK lacks source luci-base's language Kconfig; select this hidden
        # translation explicitly for package-only compilation, not via defconfig.
        language = ['CONFIG_PACKAGE_luci-i18n-amlogic-zh-cn=m'] if name == 'amlogic' else []
        run('make', f'package/luci-app-{name}/compile', 'NO_DEPS=1', *language, 'V=s', '-j2', cwd=sdk)
    built = [p for p in (sdk / 'bin/packages').rglob('*.apk')
             if p.name.startswith(('luci-app-openclash-', 'luci-app-amlogic-', 'luci-i18n-amlogic-zh-cn-'))]
    if len(built) != 3:
        raise RuntimeError('Expected OpenClash, original toolbox and its Chinese translation')
    for path in built:
        run(apk, '--keys-dir', ib / 'keys', 'verify', path)
        shutil.copy2(path, ib / 'packages' / path.name)
    if 'CONFIG_SIGNATURE_CHECK=y' not in (ib / '.config').read_text():
        raise RuntimeError('ImageBuilder signature checking must remain enabled')
    # Official mkndx-only exception, never an installation option.
    run(apk, '--keys-dir', ib / 'keys', 'mkndx', '--allow-untrusted', '--sign-key', key,
        '--output', ib / 'packages/packages.adb', *sorted((ib / 'packages').glob('*.apk')))
    run(apk, '--keys-dir', ib / 'keys', 'verify', ib / 'packages/packages.adb')
    return {p.name: digest(p) for p in built}


def stage_common(stage):
    # Keep upstream first-boot/partition/backup helpers. The APK owns toolbox defaults.
    shutil.copytree(REPO / 'make-openwrt/openwrt-files/common-files', stage / 'common', dirs_exist_ok=True)
    (stage / 'common/etc/config/amlogic').unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=REPO / '.amp/in/cache')
    parser.add_argument('--work', type=Path, default=REPO / '.amp/in/build')
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    if not args.verify_only and (os.environ.get('GITHUB_ACTIONS') != 'true'
                                or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'
                                or os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch'):
        raise RuntimeError('Full build/loop-image packaging requires manual workflow_dispatch on a GitHub-hosted runner')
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
        print('PASS: pinned source/boot inputs, signed release manifest and current fixed-version N1 kernel; APK closure not checked')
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
    run('python3', '-B', '-m', 'unittest', 'discover', '-s', HERE, '-p', 'test_*.py',
        env=dict(os.environ, N1_TEST_APK=str(apk)))
    built = prepare_packages(ib, sdk, assets, work)
    config = (ib / '.config').read_text()
    for option in ('TARGET_ROOTFS_EXT4FS', 'TARGET_ROOTFS_SQUASHFS', 'TARGET_IMAGES_GZIP'):
        config = config.replace(f'CONFIG_{option}=y', f'# CONFIG_{option} is not set')
    (ib / '.config').write_text(config + '\nCONFIG_TARGET_ROOTFS_TARGZ=y\n')
    packages = [line.strip() for line in (HERE / 'packages.txt').read_text().splitlines()
                if line.strip() and not line.startswith('#')]
    profile = next(s.split(':=', 1)[1] for s in (ib / '.profiles.mk').read_text().splitlines()
                   if s.startswith('DEVICE_generic_PACKAGES:='))
    selection = ' '.join(['-' + p for p in profile.split()] + packages)
    userspace_work = work / 'userspace'
    userspace_report = select_userspace(ib, cache, userspace_work, selection)
    # All packages are already authenticated local inputs. Target initialization
    # must not download subscriptions, cores or other unreviewed build inputs.
    # fakeroot uses loopback IPC; this namespace has no external interfaces.
    run('sudo', 'unshare', '--net', '--', 'sh', '-ec',
        'ip link set lo up; exec "$@"', 'n1-offline-imagebuilder',
        'setpriv', '--reuid', os.getuid(),
        '--regid', os.getgid(), '--clear-groups', 'make', 'image',
        'PROFILE=generic', 'PACKAGES=' + selection,
        'DISABLED_SERVICES=openclash tailscale', cwd=ib)
    import userspace
    userspace.verify_candidate(userspace_work, userspace_report)
    userspace.check_installed(ib / 'build_dir/target-aarch64_generic_musl/root-armsr', userspace_report)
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
    shutil.copy2(userspace_work / 'review.json', stage / 'provenance/official-userspace.json')
    for name in ('official-apks.lock.json', 'official-indexes.lock.json'):
        shutil.copy2(userspace_work / 'profile' / name, stage / 'provenance' / name)
    shutil.copy2(ib / 'keys/local-public-key.pem', stage / 'provenance/openclash-build-public.pem')
    (stage / 'provenance/userspace-build.json').write_text(json.dumps({
        'checkout': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
        'local_apks_sha256': built,
        'openclash_offline_init_patch_sha256': digest(HERE / 'openclash-offline-init.patch'),
        'amlogic_no_docker_patch_sha256': digest(HERE / 'amlogic-no-docker.patch'),
        'rootfs_profile': 'generic', 'rootfs_archive': rootfs.name, 'rootfs_sha256': digest(rootfs),
        'package_signature': 'ephemeral local build key; not an upstream author signature'
    }, indent=2) + '\n')
    stage_common(stage)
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
