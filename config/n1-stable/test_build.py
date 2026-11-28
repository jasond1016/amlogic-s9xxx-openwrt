import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from build import select_rootfs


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


if __name__ == '__main__':
    unittest.main()
