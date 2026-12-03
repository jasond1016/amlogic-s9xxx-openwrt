import hashlib
import json
from pathlib import Path
import shlex
import tempfile
import unittest

from build import select_rootfs
from finalize import configure_dnsmasq, configure_module_autoload, configure_ntp, configure_openclash, configure_system, configure_toolbox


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
        for directory in ('etc/init.d', 'etc/modules.d', 'etc/modules-boot.d', 'etc/config', 'etc/rc.d'):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.boot.mkdir()

    def test_native_toolbox_defaults_select_custom_series_and_preserve_data_not_old_system(self):
        path = self.root / 'etc/config/amlogic'
        path.write_text("config amlogic 'config'\n"
                        "\toption amlogic_firmware_repo 'https://github.com/ophub/amlogic-s9xxx-openwrt'\n"
                        "\toption amlogic_firmware_tag 'OpenWrt'\n"
                        "\toption amlogic_write_bootloader '1'\n")
        configure_toolbox(self.root)
        settings = dict(shlex.split(line)[1:] for line in path.read_text().splitlines()
                        if line.strip().startswith('option '))
        self.assertEqual(settings, {
            'amlogic_firmware_repo': 'https://github.com/jasond1016/amlogic-s9xxx-openwrt',
            'amlogic_firmware_tag': 'n1-stable-25.12.6-', 'amlogic_write_bootloader': '0'})
        paths = (self.root / 'etc/amlogic_backup_list.conf').read_text().splitlines()
        for name in ('config/network', 'dropbear', 'shadow', 'config/openclash',
                     'openclash/custom', 'openclash/config', 'config/tailscale', 'tailscale', 'nftables.d'):
            self.assertIn('./etc/' + name, paths)
        for name in ('./etc', './etc/', './etc/config', './etc/config/', './etc/fstab',
                     './etc/openclash/core', './etc/apk', './etc/rc.d', './lib/apk/db'):
            self.assertNotIn(name, paths)

    def test_system_factory_defaults_use_utc_plus_eight_and_preserve_other_settings(self):
        configure_system(self.root)
        sections = {}
        for line in (self.root / 'etc/config/system').read_text().splitlines():
            words = shlex.split(line, comments=True)
            if not words:
                continue
            if words[0] == 'config':
                section = tuple(words[1:])
                self.assertNotIn(section, sections)
                sections[section] = {}
            else:
                self.assertIn(words[0], ('option', 'list'))
                self.assertEqual(len(words), 3)
                sections[section].setdefault(words[1], []).append(words[2])
        self.assertEqual(sections, {
            ('system',): {'hostname': ['n1'], 'timezone': ['CST-8'], 'zonename': ['Asia/Shanghai']},
            ('timeserver', 'ntp'): {'enabled': ['1'], 'enable_server': ['0'],
                                   'server': ['0.openwrt.pool.ntp.org', '1.openwrt.pool.ntp.org']}})

    def test_dnsmasq_factory_defaults_use_loopback_and_auto_upstream_without_dhcp(self):
        path = self.root / 'etc/config/dhcp'
        path.write_text("config dnsmasq\n\toption noresolv '1'\n"
                        "\tlist server '127.0.0.1#7874'\n")
        (self.root / 'etc/init.d/dnsmasq').write_text('#!/bin/sh /etc/rc.common\nSTART=19\n')
        links = self.root / 'etc/rc.d'
        preserved = {'S19sysntpd': '../init.d/sysntpd', 'S50dropbear': '../init.d/dropbear'}
        for name, target in preserved.items():
            (links / name).symlink_to(target)
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                configure_dnsmasq(self.root)
                sections = {}
                for line in path.read_text().splitlines():
                    words = shlex.split(line, comments=True)
                    if not words:
                        continue
                    if words[0] == 'config':
                        section = tuple(words[1:])
                        self.assertNotIn(section, sections)
                        sections[section] = {}
                    else:
                        self.assertIn(words[0], ('option', 'list'))
                        self.assertEqual(len(words), 3)
                        sections[section].setdefault(words[1], []).append(words[2])
                self.assertEqual(set(sections), {('dnsmasq',), ('dhcp', 'lan'),
                                                 ('dhcp', 'wan'), ('odhcpd', 'odhcpd')})
                dns = sections[('dnsmasq',)]
                for key, value in {'localuse': '1', 'cachelocal': '1', 'cachesize': '0',
                                   'nonwildcard': '1', 'localservice': '1', 'noresolv': '0',
                                   'resolvfile': '/tmp/resolv.conf.d/resolv.conf.auto'}.items():
                    self.assertEqual(dns[key], [value])
                self.assertEqual(dns['interface'], ['loopback'])
                self.assertEqual(dns['listen_address'], ['127.0.0.1', '::1'])
                self.assertEqual(dns.get('port', ['53']), ['53'])
                self.assertNotIn('server', dns)
                self.assertNotIn('7874', path.read_text())
                for interface in ('lan', 'wan'):
                    self.assertEqual(sections[('dhcp', interface)],
                                     {'interface': [interface], 'ignore': ['1'],
                                      'dhcpv4': ['disabled'], 'dhcpv6': ['disabled'],
                                      'ra': ['disabled']})
                self.assertEqual(sections[('odhcpd', 'odhcpd')]['maindhcp'], ['0'])
                self.assertEqual((links / 'S19dnsmasq').readlink(), Path('../init.d/dnsmasq'))
                self.assertTrue((links / 'S19dnsmasq').is_file())
                self.assertEqual({p.name: str(p.readlink()) for p in links.iterdir()},
                                 dict(preserved, S19dnsmasq='../init.d/dnsmasq'))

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
        (self.boot / 'config-6.12.120-ophub').write_text(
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
        (self.boot / 'config-6.12.120-ophub').write_text('CONFIG_BTRFS_FS=m\n')
        with self.assertRaisesRegex(RuntimeError, 'BTRFS_FS is not built in'):
            configure_module_autoload(self.root, self.boot, [{'name': 'tun'}])
        self.assertTrue(link.is_symlink())


if __name__ == '__main__':
    unittest.main()
