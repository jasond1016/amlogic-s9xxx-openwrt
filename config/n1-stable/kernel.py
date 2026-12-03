"""Fixed-version ophub acquisition and independent N1 compatibility checks."""
import gzip
import hashlib
import json
import lzma
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tarfile
import time
import urllib.request
import zlib

HERE = Path(__file__).resolve().parent
VERSION = '6.12.120'
RELEASE = VERSION + '-ophub'
API = 'https://api.github.com/repos/ophub/kernel'
DOWNLOAD = 'https://github.com/ophub/kernel/releases/download/kernel_stable/' + VERSION + '.tar.gz'
DTB = 'meson-gxl-s905d-phicomm-n1.dtb'
# These are reviewed hardware/ABI requirements, NOT inferred from a new archive.
REQUIRED_CONFIG = ('ARM64 ARCH_MESON SMP MODULES MODULE_UNLOAD PREEMPT_BUILD '
                   'PREEMPT_DYNAMIC IKCONFIG BLK_DEV_INITRD RD_XZ DEVTMPFS '
                   'BTRFS_FS VFAT_FS CRYPTO_HASH CRYPTO_CRC32C STMMAC_ETH '
                   'DWMAC_MESON MESON_GXL_PHY USB USB_XHCI_HCD USB_XHCI_PLATFORM '
                   'USB_DWC3 USB_STORAGE SCSI MMC MMC_MESON_GX WATCHDOG '
                   'MESON_GXBB_WATCHDOG UNIX INET IPV6 NETFILTER NET_NS').split()
BUILTINS = ('kernel/fs/btrfs/btrfs.ko', 'kernel/fs/fat/vfat.ko',
            'kernel/crypto/crypto_hash.ko', 'kernel/crypto/crc32c_generic.ko',
            'kernel/drivers/net/ethernet/stmicro/stmmac/dwmac-meson.ko',
            'kernel/drivers/usb/storage/usb-storage.ko',
            'kernel/drivers/mmc/host/meson-gx-mmc.ko')
VERMAGIC = RELEASE + ' SMP preempt mod_unload aarch64'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def api(url):
    request = urllib.request.Request(url + '?n1_check=' + str(time.time_ns()), headers={'Accept': 'application/vnd.github+json',
        'User-Agent': 'n1-fixed-kernel', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def asset_identity(release):
    if (release.get('tag_name') != 'kernel_stable' or release.get('draft')
            or release.get('html_url') != 'https://github.com/ophub/kernel/releases/tag/kernel_stable'):
        raise RuntimeError('Unexpected official kernel release identity')
    matches = [a for a in release['assets'] if a.get('name') == VERSION + '.tar.gz']
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one fixed-version kernel asset')
    asset = matches[0]
    if (not isinstance(asset.get('id'), int) or asset['id'] <= 0
            or asset.get('url') != API + '/releases/assets/' + str(asset['id'])
            or asset.get('browser_download_url') != DOWNLOAD or asset.get('state') != 'uploaded'
            or not isinstance(asset.get('size'), int) or asset['size'] <= 0
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', asset.get('digest') or '')):
        raise RuntimeError('Kernel asset lacks a valid official identity/size/SHA-256 digest')
    return {key: asset[key] for key in ('id', 'name', 'url', 'browser_download_url',
                                       'size', 'digest', 'state', 'created_at', 'updated_at')}


def download(url, path):
    subprocess.run(['curl', '--fail', '--location', '--proto', '=https', '--tlsv1.2',
                    '--retry', '2', '--output', str(path), url], check=True)


def fetch_current(cache):
    before = api(API + '/releases/tags/kernel_stable')
    asset = asset_identity(before)
    # Content addressed cache: an old same-name download is never overwritten/reused.
    path = cache / 'kernel-assets' / (str(asset['id']) + '-' + asset['digest'][7:]) / asset['name']
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        partial = path.with_suffix('.part')
        try:
            download(asset['browser_download_url'], partial)
            if partial.stat().st_size != asset['size'] or sha(partial.read_bytes()) != asset['digest'][7:]:
                raise RuntimeError('Official kernel download size/digest mismatch or replacement race')
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    if path.stat().st_size != asset['size'] or sha(path.read_bytes()) != asset['digest'][7:]:
        raise RuntimeError('Cached kernel does not match current official API digest')
    after = api(API + '/releases/tags/kernel_stable')
    direct = api(asset['url'])
    if (before['id'] != after['id'] or asset_identity(after) != asset
            or any(direct.get(k) != v for k, v in asset.items())):
        raise RuntimeError('Official kernel asset changed during acquisition; retry a fresh build')
    return path, {'repository': 'ophub/kernel', 'tag': 'kernel_stable',
                  'release_id': before['id'], **asset}


def members(archive):
    """Inspect names before reading/extracting anything; no devices or link traversal."""
    found = {}
    links = []
    for member in archive:
        path = PurePosixPath(member.name)
        name = str(path)
        if path.is_absolute() or '..' in path.parts or name in found:
            raise RuntimeError('Unsafe or duplicate kernel archive member: ' + member.name)
        if member.issym():
            # ophub's unused build link points at its build host. It has no children.
            if name != RELEASE + '/build':
                raise RuntimeError('Unexpected kernel archive link: ' + name)
            links.append(name)
        elif not member.isfile() and not member.isdir():
            raise RuntimeError('Unsupported kernel archive member: ' + name)
        found[name] = member
    if any(name.startswith(link + '/') for link in links for name in found):
        raise RuntimeError('Kernel archive writes through a symlink')
    return found


def regular(archive, entries, name):
    if name not in entries or not entries[name].isfile():
        raise RuntimeError('Missing regular kernel payload: ' + name)
    return archive.extractfile(entries[name]).read()


def modinfo(data):
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<HH', data, 16) != (1, 183):
        raise RuntimeError('Expected an AArch64 ELF64 relocatable module')
    offset = struct.unpack_from('<Q', data, 40)[0]
    size, count, strings = struct.unpack_from('<HHH', data, 58)
    if size != 64 or strings >= count or offset + count * size > len(data):
        raise RuntimeError('Invalid module section table')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, offset + i * size) for i in range(count)]
    names = sections[strings]
    names = data[names[4]:names[4] + names[5]]
    matches = [s for s in sections if names[s[0]:].split(b'\0', 1)[0] == b'.modinfo']
    if len(matches) != 1 or matches[0][4] + matches[0][5] > len(data):
        raise RuntimeError('Missing/invalid module modinfo')
    section = matches[0]
    info = {}
    for entry in data[section[4]:section[4] + section[5]].split(b'\0'):
        if b'=' in entry:
            key, value = entry.decode().split('=', 1)
            if key in ('name', 'depends', 'vermagic'):
                if key in info:
                    raise RuntimeError('Duplicate module identity')
                info[key] = value.strip()
    return info


def check_module(data, policy):
    info = modinfo(data)
    if (info.get('name') != policy['name'] or info.get('vermagic') != VERMAGIC
            or set(filter(None, info.get('depends', '').split(','))) != set(policy['depends'])):
        raise RuntimeError('Module version/ABI/dependency closure mismatch: ' + policy['name'])


def check_dtb(data):
    if len(data) < 40:
        raise RuntimeError('Truncated N1 DTB')
    magic, total, structure, strings, _, version, compatible, _, string_size, structure_size = struct.unpack_from('>10I', data)
    if (magic != 0xd00dfeed or total != len(data) or version != 17 or compatible > 17
            or strings + string_size > total or structure + structure_size > total):
        raise RuntimeError('Invalid N1 DTB header')
    position, depth, root, ended = structure, 0, {}, False
    while position < structure + structure_size:
        token = struct.unpack_from('>I', data, position)[0]
        position += 4
        if token == 1:
            position = (data.index(b'\0', position) + 4) & ~3
            depth += 1
        elif token == 2:
            depth -= 1
            if depth < 0:
                raise RuntimeError('Unbalanced N1 DTB structure')
        elif token == 3:
            length, name = struct.unpack_from('>II', data, position)
            position += 8
            if position + length > structure + structure_size or name >= string_size:
                raise RuntimeError('Invalid N1 DTB property')
            key = data[strings + name:strings + string_size].split(b'\0', 1)[0].decode()
            if depth == 1:
                root[key] = data[position:position + length]
            position = (position + length + 3) & ~3
        elif token == 9:
            ended = depth == 0
            break
        elif token != 4:
            raise RuntimeError('Invalid N1 DTB structure')
    if not ended:
        raise RuntimeError('Incomplete N1 DTB structure')
    if (root.get('model') != b'Phicomm N1\0'
            or root.get('compatible', b'').split(b'\0')[:3] != [b'phicomm,n1', b'amlogic,s905d', b'amlogic,meson-gxl']):
        raise RuntimeError('DTB is not the reviewed N1/S905D hardware')


def check_initrd(data):
    raw = lzma.decompress(data) if data.startswith(b'\xfd7zXZ\0') else gzip.decompress(data)
    position, files = 0, set()
    while raw[position:position + 6] in (b'070701', b'070702'):
        header = raw[position:position + 110]
        length, namesize = int(header[54:62], 16), int(header[94:102], 16)
        name = raw[position + 110:position + 110 + namesize - 1].decode()
        position = (position + 110 + namesize + 3) & ~3
        if name == 'TRAILER!!!':
            if 'init' not in files:
                raise RuntimeError('Initramfs has no init')
            return
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or position + length > len(raw):
            raise RuntimeError('Invalid initramfs path/length')
        parts = path.parts
        if 'modules' in parts and parts[:parts.index('modules')] in (('lib',), ('usr', 'lib')):
            index = parts.index('modules') + 1
            if len(parts) > index and parts[index] != RELEASE:
                raise RuntimeError('Initramfs module release mismatch')
        files.add(str(path))
        position = (position + length + 3) & ~3
    raise RuntimeError('Invalid/truncated initramfs cpio')


def check_boot(boot):
    config = boot['config-' + RELEASE]
    options = set(config.decode().splitlines())
    if not all('CONFIG_' + name + '=y' in options for name in REQUIRED_CONFIG):
        raise RuntimeError('Missing required N1 kernel configuration')
    image = boot['zImage']
    if (len(image) < 64 or image[56:60] != b'ARMd'
            or b'Linux version ' + RELEASE.encode() + b' ' not in image):
        raise RuntimeError('Kernel image architecture/version mismatch')
    start, end = image.find(b'IKCFG_ST'), image.find(b'IKCFG_ED')
    if start < 0 or end <= start or gzip.decompress(image[start + 8:end]) != config:
        raise RuntimeError('Kernel embedded configuration does not match boot config')
    ramdisk = boot['uInitrd']
    if len(ramdisk) < 64:
        raise RuntimeError('Truncated U-Boot ramdisk')
    magic, hcrc, _, length, _, _, crc, os_id, arch, kind, _ = struct.unpack_from('>7I4B', ramdisk)
    if (magic != 0x27051956 or (os_id, arch, kind) != (5, 22, 3)
            or length != len(ramdisk) - 64
            or zlib.crc32(ramdisk[:4] + bytes(4) + ramdisk[8:64]) != hcrc
            or zlib.crc32(ramdisk[64:]) != crc
            or ramdisk[64:] != boot['initrd.img-' + RELEASE]):
        raise RuntimeError('U-Boot initrd integrity/architecture mismatch')
    check_initrd(ramdisk[64:])
    check_dtb(boot['dtb/amlogic/' + DTB])


def inspect_archive(path, dest):
    """Validate one whole archive and stage its original inner files and N1 payloads."""
    dest.mkdir(parents=True, exist_ok=False)
    policy = read_json(HERE / 'modules.lock.json')
    with tarfile.open(path) as outer:
        entries = members(outer)
        sums = regular(outer, entries, VERSION + '/sha256sums').decode()
        expected = {}
        for line in sums.splitlines():
            match = re.fullmatch(r'([0-9a-f]{64})  ([\w.-]+\.tar\.gz)', line)
            if not match or match[2] in expected:
                raise RuntimeError('Invalid/duplicate internal kernel checksum')
            expected[match[2]] = match[1]
        required = {kind + '-' + RELEASE + '.tar.gz' for kind in
                    ('boot', 'modules', 'dtb-amlogic', 'dtb-allwinner', 'dtb-rockchip', 'header')}
        if set(expected) != required or set(entries) - {VERSION, VERSION + '/sha256sums'} != {VERSION + '/' + p for p in required}:
            raise RuntimeError('Kernel archive version/layout/manifest mismatch')
        folder = dest / VERSION
        folder.mkdir()
        (folder / 'sha256sums').write_text(sums)
        for name, digest in expected.items():
            data = regular(outer, entries, VERSION + '/' + name)
            if sha(data) != digest:
                raise RuntimeError('Internal kernel checksum mismatch: ' + name)
            (folder / name).write_bytes(data)
    boot = {}
    metadata = {}
    dynamic = []
    full_modules = []
    root = dest / 'payload/root'
    for kind in ('boot', 'dtb-amlogic', 'modules'):
        with tarfile.open(folder / (kind + '-' + RELEASE + '.tar.gz')) as inner:
            entries = members(inner)
            if kind == 'boot':
                mapping = {name: name for name in ('config-' + RELEASE, 'initrd.img-' + RELEASE, 'System.map-' + RELEASE)}
                mapping.update({'vmlinuz-' + RELEASE: 'zImage', 'uInitrd-' + RELEASE: 'uInitrd'})
                if {n for n, m in entries.items() if m.isfile()} != set(mapping):
                    raise RuntimeError('Unexpected boot payload/version')
                boot.update({target: regular(inner, entries, source) for source, target in mapping.items()})
            elif kind == 'dtb-amlogic':
                boot['dtb/amlogic/' + DTB] = regular(inner, entries, DTB)
            else:
                if any(PurePosixPath(n).parts[0] != RELEASE for n in entries):
                    raise RuntimeError('Module archive release mismatch')
                for name, member in entries.items():
                    if not member.isfile():
                        continue
                    data = regular(inner, entries, name)
                    target = root / 'lib/modules' / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                    if name.endswith('.ko'):
                        info = modinfo(data)
                        if info.get('vermagic') != VERMAGIC or not info.get('name'):
                            raise RuntimeError('Full module tree ABI mismatch: ' + name)
                        full_modules.append({'file': str(PurePosixPath(name).relative_to(RELEASE)),
                                             'name': info['name'], 'sha256': sha(data),
                                             'depends': list(filter(None, info.get('depends', '').split(',')))})
                for entry in policy:
                    data = regular(inner, entries, RELEASE + '/' + entry['file'])
                    check_module(data, entry)
                    dynamic.append(dict(entry, sha256=sha(data)))
                    target = root / 'lib/modules' / RELEASE / entry['file']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                for name in ('modules.builtin', 'modules.builtin.modinfo'):
                    data = regular(inner, entries, RELEASE + '/' + name)
                    (root / 'lib/modules' / RELEASE / name).write_bytes(data)
                    metadata[name] = sha(data)
                builtin = (root / 'lib/modules' / RELEASE / 'modules.builtin').read_text().splitlines()
                if not set(BUILTINS).issubset(builtin):
                    raise RuntimeError('Required N1 hardware modules are not built in')
    check_boot(boot)
    for name, data in boot.items():
        target = dest / 'payload/boot' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    baseline = next(a for a in read_json(HERE / 'inputs.lock.json')['assets'] if a['file'] == VERSION + '.tar.gz')
    return {'schema': 1, 'release': RELEASE, 'archive_sha256': sha(path.read_bytes()),
            'inner_sha256': expected, 'modules': dynamic, 'full_modules': full_modules,
            'builtin_sha256': metadata,
            'boot_sha256': {n: sha(b) for n, b in boot.items()},
            'changes': {'archive_from_reviewed_baseline': sha(path.read_bytes()) != baseline['sha256'],
                        'modules_from_reviewed_baseline': [a['name'] for a, b in zip(dynamic, policy) if a['sha256'] != b['sha256']]}}


def prepare_current(cache, dest):
    path, asset = fetch_current(cache)
    record = inspect_archive(path, dest)
    if record['archive_sha256'] != asset['digest'][7:] or path.stat().st_size != asset['size']:
        raise RuntimeError('Kernel changed locally during validation')
    record['asset'] = asset
    record['policy'] = 'fixed version, current official asset; same checkout may produce different kernel bytes'
    (dest / 'kernel-build.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def verify_tree(root, boot, record):
    policy = read_json(HERE / 'modules.lock.json')
    required_boot = {'zImage', 'uInitrd', 'config-' + RELEASE, 'initrd.img-' + RELEASE,
                     'System.map-' + RELEASE, 'dtb/amlogic/' + DTB}
    if (set(record['boot_sha256']) != required_boot
            or set(record['builtin_sha256']) != {'modules.builtin', 'modules.builtin.modinfo'}):
        raise RuntimeError('Incomplete per-build kernel manifest')
    if record['release'] != RELEASE or [{k: p[k] for k in ('name', 'file', 'depends')} for p in record['modules']] != [
            {k: p[k] for k in ('name', 'file', 'depends')} for p in policy]:
        raise RuntimeError('Per-build kernel manifest differs from independent version/module policy')
    modules = root / 'lib/modules' / RELEASE
    full = record['full_modules']
    if ({p['file'] for p in record['modules']} - {p['file'] for p in full}
            or {str(p.relative_to(modules)) for p in modules.rglob('*.ko') if not p.is_symlink()}
            != {p['file'] for p in full}):
        raise RuntimeError('Full module tree differs from authenticated archive')
    for entry in full:
        data = (modules / entry['file']).read_bytes()
        if sha(data) != entry['sha256']:
            raise RuntimeError('Staged module payload mismatch: ' + entry['file'])
        check_module(data, entry)
    for entry in record['modules']:
        data = (root / 'lib/modules' / RELEASE / entry['file']).read_bytes()
        if sha(data) != entry['sha256']:
            raise RuntimeError('Staged module payload mismatch: ' + entry['file'])
        check_module(data, entry)
    for name, digest in record['builtin_sha256'].items():
        if sha((root / 'lib/modules' / RELEASE / name).read_bytes()) != digest:
            raise RuntimeError('Staged kernel builtin metadata mismatch')
    if not set(BUILTINS).issubset((root / 'lib/modules' / RELEASE / 'modules.builtin').read_text().splitlines()):
        raise RuntimeError('Required N1 hardware modules are not built in')
    payload = {name: (boot / name).read_bytes() for name in record['boot_sha256']}
    if any(sha(data) != record['boot_sha256'][name] for name, data in payload.items()):
        raise RuntimeError('Staged kernel boot payload mismatch')
    check_boot(payload)
