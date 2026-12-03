import copy
import gzip
import io
import json
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zlib

import kernel


def tar(files):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w:gz') as archive:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return output.getvalue()


def cpio(files):
    result = b''
    for name, data in [*files.items(), ('TRAILER!!!', b'')]:
        fields = [1, 0o100755, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0]
        result += b'070701' + ''.join(f'{n:08x}' for n in fields).encode() + name.encode() + b'\0'
        result += bytes(-len(result) % 4)
        result += data
        result += bytes(-len(result) % 4)
    return result


def module(entry, marker):
    info = (f"name={entry['name']}\0depends={','.join(entry['depends'])}\0"
            'vermagic=6.12.120-ophub SMP preempt mod_unload aarch64\0'
            f'build={marker}\0').encode()
    names = b'\0.shstrtab\0.modinfo\0'
    offset = (64 + len(names) + len(info) + 7) & ~7
    header = struct.pack('<16sHHIQQQIHHHHHH', b'\x7fELF\x02\x01\x01' + bytes(9),
                         1, 183, 1, 0, 0, offset, 0, 64, 0, 0, 64, 3, 1)
    sections = bytes(64) + struct.pack('<IIQQQQIIQQ', 1, 3, 0, 0, 64, len(names), 0, 0, 1, 0)
    sections += struct.pack('<IIQQQQIIQQ', 11, 1, 0, 0, 64 + len(names), len(info), 0, 0, 1, 0)
    return (header + names + info).ljust(offset, b'\0') + sections


def dtb():
    strings = b'model\0compatible\0'
    tree = struct.pack('>I', 1) + bytes(4)
    for name, value in [(0, b'Phicomm N1\0'),
                        (6, b'phicomm,n1\0amlogic,s905d\0amlogic,meson-gxl\0')]:
        tree += struct.pack('>III', 3, len(value), name) + value
        tree += bytes(-len(tree) % 4)
    tree += struct.pack('>II', 2, 9)
    return struct.pack('>10I', 0xd00dfeed, 56 + len(tree) + len(strings), 56,
                       56 + len(tree), 40, 17, 16, 0, len(strings), len(tree)) + bytes(16) + tree + strings


class KernelPolicyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = json.loads((Path(__file__).parent / 'modules.lock.json').read_text())
        self.counter = 0

    def archive(self, marker='first', fault=None):
        release = '6.12.120-ophub'
        # Independent fixture: hardware requirements do not come from REQUIRED_CONFIG.
        config = ('ARM64 ARCH_MESON SMP MODULES MODULE_UNLOAD PREEMPT_BUILD PREEMPT_DYNAMIC '
                  'IKCONFIG BLK_DEV_INITRD RD_XZ DEVTMPFS BTRFS_FS VFAT_FS CRYPTO_HASH '
                  'CRYPTO_CRC32C STMMAC_ETH DWMAC_MESON MESON_GXL_PHY USB USB_XHCI_HCD '
                  'USB_XHCI_PLATFORM USB_DWC3 USB_STORAGE SCSI MMC MMC_MESON_GX WATCHDOG '
                  'MESON_GXBB_WATCHDOG UNIX INET IPV6 NETFILTER NET_NS').split()
        config = ''.join('CONFIG_' + n + '=y\n' for n in config).encode()
        if fault == 'missing-function':
            config = config.replace(b'CONFIG_BTRFS_FS=y', b'CONFIG_BTRFS_FS=m')
        image = bytes(56) + b'ARMd' + bytes(4) + b'Linux version 6.12.120-ophub ' + marker.encode()
        image += b'IKCFG_ST' + gzip.compress(config) + b'IKCFG_ED'
        if fault == 'kernel-version':
            image = image.replace(b'6.12.120-ophub', b'6.12.119-ophub')
        if fault == 'image-config':
            config += b'CONFIG_UNREVIEWED=y\n'
        rd = gzip.compress(cpio({'init': b'#!/bin/sh\n',
                                'lib/modules/' + ('6.12.119-ophub' if fault == 'initrd-version' else release) + '/test.ko': b'fixture'}))
        header = struct.pack('>7I4B', 0x27051956, 0, 0, len(rd), 0, 0, zlib.crc32(rd), 5, 22, 3, 1) + bytes(32)
        ramdisk = header[:4] + struct.pack('>I', zlib.crc32(header)) + header[8:] + rd
        if fault == 'initrd-crc':
            ramdisk = ramdisk[:-1] + bytes([ramdisk[-1] ^ 1])
        boot = {'config-' + release: config, 'vmlinuz-' + release: image,
                'initrd.img-' + release: rd, 'uInitrd-' + release: ramdisk,
                'System.map-' + release: b'fixture map\n'}
        modules = {release + '/' + p['file']: module(p, marker) for p in self.policy}
        modules[release + '/kernel/drivers/fixture.ko'] = module(
            {'name': 'fixture', 'depends': []}, marker)
        first = release + '/' + self.policy[0]['file']
        if fault == 'module-version':
            modules[first] = modules[first].replace(b'6.12.120-ophub', b'6.12.119-ophub')
        if fault == 'module-dependency':
            modules[first] = modules[first].replace(b'depends=nfnetlink', b'depends=xxxxxxxx')
        if fault == 'missing-module':
            del modules[first]
        if fault == 'truncated-module':
            modules[first] = b'\x7fELF\x02\x01'
        modules[release + '/modules.builtin'] = ('\n'.join([
            'kernel/fs/btrfs/btrfs.ko', 'kernel/fs/fat/vfat.ko', 'kernel/crypto/crypto_hash.ko',
            'kernel/crypto/crc32c_generic.ko', 'kernel/drivers/net/ethernet/stmicro/stmmac/dwmac-meson.ko',
            'kernel/drivers/usb/storage/usb-storage.ko', 'kernel/drivers/mmc/host/meson-gx-mmc.ko']) + '\n').encode()
        modules[release + '/modules.builtin.modinfo'] = b'fixture builtin metadata\n'
        n1 = dtb()
        if fault == 'wrong-hardware':
            n1 = n1.replace(b'phicomm,n1', b'phicomm,n2')
        if fault == 'incomplete-dtb':
            n1 = n1.replace(struct.pack('>II', 2, 9), struct.pack('>II', 4, 4))
        parts = {'boot': tar(boot), 'modules': tar(modules), 'dtb-amlogic': tar({kernel.DTB: n1}),
                 'dtb-rockchip': tar({}), 'dtb-allwinner': tar({}), 'header': tar({})}
        parts = {name + '-' + release + '.tar.gz': value for name, value in parts.items()}
        sums = ''.join(kernel.sha(b) + '  ' + n + '\n' for n, b in parts.items()).encode()
        if fault == 'internal-checksum':
            name = 'boot-' + release + '.tar.gz'
            parts[name] += b'changed after manifest'
        files = {'6.12.120/' + n: b for n, b in parts.items()}
        files['6.12.120/sha256sums'] = sums
        if fault == 'wrong-version':
            files = {n.replace('6.12.120', '6.12.121'): b for n, b in files.items()}
        if fault == 'traversal':
            files['../outside'] = b'unsafe'
        self.counter += 1
        path = self.root / f'input-{self.counter}.tar.gz'
        path.write_bytes(tar(files))
        return path

    def release(self, archive, identity=123):
        asset = {'id': identity, 'name': '6.12.120.tar.gz', 'url': kernel.API + '/releases/assets/' + str(identity),
                 'browser_download_url': kernel.DOWNLOAD, 'state': 'uploaded', 'size': archive.stat().st_size,
                 'digest': 'sha256:' + kernel.sha(archive.read_bytes()), 'created_at': '2026-12-01T00:00:00Z',
                 'updated_at': '2026-12-01T00:00:01Z'}
        return {'id': 77, 'tag_name': 'kernel_stable', 'draft': False,
                'html_url': 'https://github.com/ophub/kernel/releases/tag/kernel_stable', 'assets': [asset]}

    def prepare(self, archive, after=None, direct=None):
        before = self.release(archive)
        with patch.object(kernel, 'api', side_effect=[before, after or before, direct or before['assets'][0]]), \
             patch.object(kernel, 'download', side_effect=lambda url, dest: dest.write_bytes(archive.read_bytes())):
            return kernel.prepare_current(self.root / 'cache', self.root / f'work-{self.counter}')

    def test_same_version_official_rebuilds_produce_their_own_coherent_manifests(self):
        old = self.prepare(self.archive('one'))
        new = self.prepare(self.archive('two'))
        self.assertNotEqual(old['archive_sha256'], new['archive_sha256'])
        self.assertNotEqual(old['modules'][0]['sha256'], new['modules'][0]['sha256'])
        self.assertEqual(new['release'], '6.12.120-ophub')
        self.assertEqual(new['asset']['id'], 123)
        self.assertEqual(len(new['modules']), 35)
        self.assertEqual(len(new['full_modules']), 36)
        work = self.root / f'work-{self.counter}'
        kernel.verify_tree(work / 'payload/root', work / 'payload/boot', new)
        p = work / 'payload/root/lib/modules/6.12.120-ophub/kernel/drivers/fixture.ko'
        self.assertTrue(p.is_file())
        p.write_bytes(p.read_bytes() + b'tampered after validation')
        with self.assertRaisesRegex(RuntimeError, 'Staged module payload mismatch'):
            kernel.verify_tree(work / 'payload/root', work / 'payload/boot', new)

    def test_official_digest_and_identity_are_required_even_for_cached_content(self):
        source = self.archive()
        original = self.release(source)
        for key, value in [('digest', None), ('digest', 'sha256:' + '0' * 64),
                           ('size', source.stat().st_size + 1), ('url', 'https://example.com/asset'),
                           ('name', '6.12.121.tar.gz')]:
            with self.subTest(key=key, value=value):
                changed = copy.deepcopy(original)
                changed['assets'][0][key] = value
                with patch.object(kernel, 'api', return_value=changed), \
                     patch.object(kernel, 'download', side_effect=lambda url, dest: dest.write_bytes(source.read_bytes())):
                    with self.assertRaises(RuntimeError):
                        kernel.fetch_current(self.root / 'cache')

    def test_asset_replacement_and_in_place_update_races_are_rejected(self):
        for kind in ('replacement', 'in-place', 'direct-disagreement'):
            with self.subTest(kind=kind):
                source = self.archive(kind)
                after = self.release(source)
                direct = copy.deepcopy(after['assets'][0])
                if kind == 'replacement':
                    after = self.release(source, identity=124)
                elif kind == 'in-place':
                    after['assets'][0]['updated_at'] = '2026-12-02T00:00:00Z'
                else:
                    direct['digest'] = 'sha256:' + 'f' * 64
                with self.assertRaisesRegex(RuntimeError, 'changed during acquisition'):
                    self.prepare(source, after, direct)

    def test_old_flat_cache_is_ignored_and_corrupt_current_cache_is_rejected(self):
        source = self.archive()
        cache = self.root / 'cache'
        cache.mkdir()
        flat = cache / '6.12.120.tar.gz'
        flat.write_bytes(b'old same-name cached archive')
        record = self.prepare(source)
        self.assertEqual(flat.read_bytes(), b'old same-name cached archive')
        current = cache / 'kernel-assets' / ('123-' + record['archive_sha256']) / flat.name
        current.write_bytes(current.read_bytes() + b'corrupted')
        with patch.object(kernel, 'api', return_value=self.release(source)):
            with self.assertRaisesRegex(RuntimeError, 'Cached kernel'):
                kernel.fetch_current(cache)

    def test_authenticated_but_incompatible_or_internally_corrupt_archives_are_rejected(self):
        for fault in ('internal-checksum', 'wrong-version', 'kernel-version', 'missing-function',
                      'image-config', 'module-version', 'module-dependency', 'missing-module',
                      'truncated-module', 'wrong-hardware', 'incomplete-dtb',
                      'initrd-version', 'initrd-crc', 'traversal'):
            with self.subTest(fault=fault):
                with self.assertRaises(RuntimeError):
                    self.prepare(self.archive(fault=fault))


if __name__ == '__main__':
    unittest.main()
