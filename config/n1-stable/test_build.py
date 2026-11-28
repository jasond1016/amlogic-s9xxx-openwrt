import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from build import select_rootfs
from finalize import configure_module_autoload, configure_ntp, configure_openclash


class RootfsSelectionTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.selected = self.directory / 'openwrt-25.12.6-armsr-armv8-generic-targz-rootfs.tar.gz'
        self.selected.write_bytes(b'generic profile tarball')
        (self.directory / 'openwrt-25.12.6-armsr-armv8-generic-rootfs.tar.gz').write_bytes(b'global tarball')
        self.image = {'type': 'rootfs', 'filesystem': 'targz', 'name': self.selected.name,
                      'sha256': hashlib.sha256(b'generic profile tarball').hexdigest()}
        self.metadata = {'target': 'armsr/armv8', 'version_number': '25.12.6',
                         'profiles': {'generic': {'images': [
                             {'type': 'rootfs', 'filesystem': 'ext4', 'name': 'wrong-rootfs.img'},
                             self.image]},
                             'other': {'images': [dict(self.image, name='wrong-profile.tar.gz')]}}}

    def write_metadata(self):
        (self.directory / 'profiles.json').write_text(json.dumps(self.metadata))

    def test_selects_generic_targz_even_with_global_tarball_and_other_images(self):
        self.write_metadata()
        self.assertEqual(select_rootfs(self.directory), self.selected)

    def test_rejects_missing_or_ambiguous_profile_archive(self):
        for images in ([], [self.image, dict(self.image, name='duplicate.tar.gz')]):
            with self.subTest(images=images):
                self.metadata['profiles']['generic']['images'] = images
                self.write_metadata()
                with self.assertRaisesRegex(RuntimeError, 'Expected one generic targz rootfs'):
                    select_rootfs(self.directory)

    def test_rejects_wrong_target_version_and_payload(self):
        for key, wrong in (('target', 'armsr/armv7'), ('version_number', '25.12.5')):
            with self.subTest(key=key):
                original = self.metadata[key]
                self.metadata[key] = wrong
                self.write_metadata()
                with self.assertRaisesRegex(RuntimeError, 'target/version'):
                    select_rootfs(self.directory)
                self.metadata[key] = original
        self.write_metadata()
        self.selected.write_bytes(b'corrupted tarball')
        with self.assertRaisesRegex(RuntimeError, 'generated manifest'):
            select_rootfs(self.directory)


class FinalizerServicePolicyTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'root'
        self.boot = Path(self.temporary.name) / 'boot'
        for directory in ('etc/init.d', 'etc/modules.d', 'etc/modules-boot.d', 'etc/config'):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.boot.mkdir()

    def test_openclash_uses_eth0_without_enabling_proxy_or_changing_other_sections(self):
        path = self.root / 'etc/config/openclash'
        other = ("\nconfig dns_servers\n\toption enable '1'\n"
                 "\toption lan_interface_name 'leave-this-section-alone'\n")
        for prefix, existing in (('', ''), ('\n', "\toption lan_interface_name '0'\n"),
                                 ('\n\n', "\toption lan_interface_name 'br-lan'\n")):
            with self.subTest(prefix=prefix, existing=existing):
                path.write_text(prefix + "config openclash 'config'\n\toption enable '1'\n" + existing
                                + "\toption en_mode 'fake-ip'\n" + other)
                configure_openclash(self.root)
                expected = (prefix + "config openclash 'config'\n\toption enable '0'\n"
                            "\toption lan_interface_name 'eth0'\n\toption en_mode 'fake-ip'\n" + other)
                self.assertEqual(path.read_text(), expected)
                configure_openclash(self.root)
                self.assertEqual(path.read_text(), expected)

    def test_openclash_refuses_unreviewed_layout_without_writing_it(self):
        path = self.root / 'etc/config/openclash'
        for text in ("config openclash 'config'\n", "config other 'config'\n\toption enable '1'\n"):
            path.write_text(text)
            with self.assertRaises(RuntimeError):
                configure_openclash(self.root)
            self.assertEqual(path.read_text(), text)

    def test_ntp_declares_resolver_dependency_without_changing_service_policy(self):
        init = self.root / 'etc/init.d/sysntpd'
        original = ('#!/bin/sh /etc/rc.common\nstart_service() {\n'
                    '\tprocd_set_param command "$PROG" -n -N\n'
                    '\tprocd_set_param respawn\n'
                    '\tprocd_add_jail ntpd ubus\n}\n')
        init.write_text(original)
        init.chmod(0o755)
        configure_ntp(self.root)
        patched = init.read_text()
        self.assertIn('\tprocd_set_param file /etc/resolv.conf\n', patched)
        self.assertEqual(patched.replace('\tprocd_set_param file /etc/resolv.conf\n', ''), original)
        self.assertEqual(init.stat().st_mode & 0o777, 0o755)
        configure_ntp(self.root)
        self.assertEqual(init.read_text(), patched)

    def test_ntp_refuses_an_unreviewed_init_layout(self):
        init = self.root / 'etc/init.d/sysntpd'
        for text in ('# no respawn anchor\n', '\tprocd_set_param respawn\n' * 2):
            init.write_text(text)
            with self.assertRaisesRegex(RuntimeError, 'Unexpected sysntpd'):
                configure_ntp(self.root)
            self.assertEqual(init.read_text(), text)

    def test_removes_only_reviewed_redundant_boot_links_and_preserves_other_entries(self):
        bootlinks = self.root / 'etc/modules-boot.d'
        for name in ('02-crypto-hash', '04-crypto-crc32c', '30-fs-btrfs', '30-fs-vfat'):
            (bootlinks / name).symlink_to('../modules.d/' + name)
        (bootlinks / '90-netfilter').symlink_to('../modules.d/50-n1-netfilter')
        (bootlinks / '91-other').symlink_to('../modules.d/unknown')
        (bootlinks / '92-real').write_text('required_module\n')
        (self.boot / 'config-6.12.119-ophub').write_text(
            'CONFIG_CRYPTO_HASH=y\nCONFIG_CRYPTO_CRC32C=y\nCONFIG_BTRFS_FS=y\nCONFIG_VFAT_FS=y\n')
        configure_module_autoload(self.root, self.boot, [{'name': 'nf_tables'}, {'name': 'tun'}])
        self.assertEqual(sorted(p.name for p in bootlinks.iterdir()),
                         ['90-netfilter', '91-other', '92-real'])
        self.assertEqual((bootlinks / '90-netfilter').read_text(), 'nf_tables\ntun\n')
        self.assertTrue((bootlinks / '91-other').is_symlink())
        self.assertEqual((bootlinks / '92-real').read_text(), 'required_module\n')
        # A reviewed name alone is not permission to remove a different entry.
        (bootlinks / '02-crypto-hash').symlink_to('../modules.d/unknown')
        (bootlinks / '04-crypto-crc32c').write_text('required_crypto\n')
        configure_module_autoload(self.root, self.boot, [{'name': 'nf_tables'}, {'name': 'tun'}])
        self.assertEqual((bootlinks / '02-crypto-hash').readlink(), Path('../modules.d/unknown'))
        self.assertEqual((bootlinks / '04-crypto-crc32c').read_text(), 'required_crypto\n')

    def test_does_not_remove_a_boot_link_for_a_loadable_feature(self):
        link = self.root / 'etc/modules-boot.d/30-fs-btrfs'
        link.symlink_to('../modules.d/30-fs-btrfs')
        (self.boot / 'config-6.12.119-ophub').write_text('CONFIG_BTRFS_FS=m\n')
        with self.assertRaisesRegex(RuntimeError, 'BTRFS_FS is not built in'):
            configure_module_autoload(self.root, self.boot, [{'name': 'tun'}])
        self.assertTrue(link.is_symlink())


if __name__ == '__main__':
    unittest.main()
