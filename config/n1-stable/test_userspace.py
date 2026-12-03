import argparse
import contextlib
import hashlib
import io
import os
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch

import userspace as tool


class UserspaceReviewTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.profile = self.root / 'config/n1-stable'
        self.profile.mkdir(parents=True)
        for name, value in [('official-apks.lock.json', []), ('official-indexes.lock.json',
                            [{'file': 'indexes/1/packages.adb'}])]:
            tool.save(self.profile / name, value)
        (self.profile / 'indexes/1').mkdir(parents=True)
        (self.profile / 'indexes/1/packages.adb').write_bytes(b'old index')
        (self.profile / 'packages.txt').write_text('new-app\n-old-app\n')
        (self.profile / 'openclash-offline-init.patch').write_text('patch')
        for name in ('etc/fstab', 'etc/config/fstab'):
            p = self.root / 'make-openwrt/openwrt-files/common-files' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('fstab')
        self.addCleanup(patch.stopall)
        patch.object(tool, 'HERE', self.profile).start()
        patch.object(tool, 'REPO', self.root).start()
        self.work = self.root / '.amp/in/review'
        self.work.mkdir(parents=True)
        (self.work / 'profile').mkdir()
        self.report = {'schema': 1, 'source': tool.fingerprint(), 'packages': [],
                       'blockers': [], 'files': {}}

    def review(self):
        tool.save(self.work / 'review.json', self.report)
        return tool.sha(self.work / 'review.json')

    def source_bytes(self):
        return {str(p): p.read_bytes() for p in self.profile.rglob('*') if p.is_file()}

    def test_classification_distinguishes_same_version_replacement_from_upgrade(self):
        old = {'version': '1-r2', 'sha256': 'old'}
        for new, expected in [(dict(old), 'unchanged'),
                              ({'version': '1-r2', 'sha256': 'new'}, 'same-version-content-changed'),
                              ({'version': '1-r4', 'sha256': 'new'}, 'version-changed'),
                              (None, 'missing')]:
            with self.subTest(expected=expected):
                self.assertEqual(tool.classify(old, new), expected)
        self.assertEqual(tool.classify(None, old), 'added')

    def test_dependency_and_script_diffs_include_actual_old_and_new_values(self):
        old = {'info': {'depends': ['liba=2', '!conflict'], 'provides': ['dns=2']},
               'scripts': {'post-install': 'old script'}}
        new = {'info': {'depends': ['liba=3', 'libb'], 'provides': ['dns=3']},
               'scripts': {'post-install': 'new script'}, 'triggers': ['/etc/new']}
        changes = tool.metadata_changes(old, new)
        self.assertEqual(changes['depends'], {'old': ['liba=2', '!conflict'], 'new': ['liba=3', 'libb']})
        self.assertEqual(changes['scripts']['new'], {'post-install': 'new script'})
        self.assertEqual(set(changes), {'depends', 'provides', 'scripts', 'triggers'})
        self.assertEqual(tool.metadata_changes(new, new), {})

    def test_world_applies_app_additions_and_exclusions_to_pinned_baseline(self):
        path = self.work / 'world'
        path.write_text('libc=1.2\nold-app=3\nexisting-app\n')
        self.assertEqual(tool.world_selection(path), ['existing-app', 'libc=1.2', 'new-app'])

    def test_check_mode_leaves_source_unchanged(self):
        before = self.source_bytes()
        # Service boundary only: real signature/solver tests run with the host apk.
        def check(args, work):
            self.assertFalse(args.refresh)
            tool.save(work / 'review.json', {'summary': {'unchanged': 2}, 'blockers': []})
            return {'summary': {'unchanged': 2}, 'blockers': []}
        args = []
        for option in ('imagebuilder', 'cache', 'local-repo', 'local-public-key', 'world'):
            args.extend(['--' + option, str(self.work)])
        with patch.object(tool, 'audit', side_effect=check), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(tool.main(args), 0)
        self.assertEqual(self.source_bytes(), before)

    def test_refresh_without_matching_approval_never_changes_locks(self):
        before = self.source_bytes()
        self.review()
        for supplied in (None, 'wrong digest'):
            args = ['--refresh', str(self.work)]
            if supplied:
                args += ['--approve-report', supplied]
            with self.assertRaisesRegex(RuntimeError, 'Refresh requires'):
                tool.main(args)
        self.assertEqual(self.source_bytes(), before)

    def test_version_and_metadata_changes_have_separate_acceptance_gates(self):
        self.report['packages'] = [{'category': 'version-changed', 'changes': {'depends': 'changed'}}]
        digest = self.review()
        with self.assertRaisesRegex(RuntimeError, 'Version changes'):
            tool.verify_review(self.work, digest, False, True)
        with self.assertRaisesRegex(RuntimeError, 'Dependency/closure/scripts'):
            tool.verify_review(self.work, digest, True, False)
        self.assertEqual(tool.verify_review(self.work, digest, True, True), self.report)

    def test_blockers_and_changed_source_or_candidate_invalidate_approval(self):
        self.report['blockers'] = ['package missing or signature invalid']
        with self.assertRaisesRegex(RuntimeError, 'blockers'):
            tool.verify_review(self.work, self.review(), True, True)
        self.report['blockers'] = []
        candidate = self.work / 'candidate.apk'
        candidate.write_bytes(b'audited')
        self.report['files'] = {'candidate.apk': tool.sha(candidate)}
        digest = self.review()
        candidate.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'candidate changed'):
            tool.verify_review(self.work, digest, True, True)
        (self.profile / 'packages.txt').write_text('different request')
        with self.assertRaisesRegex(RuntimeError, 'source inputs changed'):
            tool.verify_review(self.work, digest, True, True)

    def test_failed_validation_does_not_publish_even_an_approved_refresh(self):
        before = self.source_bytes()
        digest = self.review()
        for failure in ('UNTRUSTED signature', 'ADB integrity error', 'unsatisfied dependency', 'finalizer failed'):
            with self.subTest(failure=failure), patch.object(tool, 'validate', side_effect=RuntimeError(failure)):
                with self.assertRaisesRegex(RuntimeError, failure):
                    tool.main(['--refresh', str(self.work), '--approve-report', digest])
                self.assertEqual(self.source_bytes(), before)

    def test_approved_refresh_publishes_complete_candidate_and_rolls_back_write_failure(self):
        for name in ('official-apks.lock.json', 'official-indexes.lock.json', 'indexes/1/packages.adb'):
            p = self.work / 'profile' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((self.profile / name).read_bytes() if name.endswith('.json') else b'new index')
        tool.save(self.work / 'profile/official-apks.lock.json', [{'name': 'new-app', 'version': '2'}])
        before = self.source_bytes()
        real_replace = tool.os.replace
        calls = 0
        def fail_second(source, target):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('simulated write failure')
            real_replace(source, target)
        with patch.object(tool.os, 'replace', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'simulated write'):
                tool.apply_refresh(self.work, tool.fingerprint())
        self.assertEqual(self.source_bytes(), before)
        tool.apply_refresh(self.work, tool.fingerprint())
        self.assertEqual(tool.load(self.profile / 'official-apks.lock.json'), [{'name': 'new-app', 'version': '2'}])
        self.assertEqual((self.profile / 'indexes/1/packages.adb').read_bytes(), b'new index')


class AuthenticatedPayloadTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('N1_TEST_APK'), 'set N1_TEST_APK to the pinned host apk for solver regression')
    def test_real_solver_rejects_unknown_constraints_instead_of_returning_empty_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            root = work / 'root'
            tool.new_root(root)
            keys = work / 'keys'
            keys.mkdir()
            repositories = work / 'repositories'
            repositories.write_text('')
            with self.assertRaisesRegex(RuntimeError, 'n1-missing-package'):
                tool.solve(Path(os.environ['N1_TEST_APK']), root, keys, repositories, ['n1-missing-package=987'])

    def test_metadata_and_each_file_must_match_authenticated_hashes(self):
        def block(kind, data):
            result = struct.pack('<I', (kind << 30) | (len(data) + 4)) + data
            return result + b'\0' * (-len(result) % 8)
        # Independent expected values and asymmetric directory/file positions.
        metadata = {'paths': [{}, {'files': [{'target': 'symlink'},
                     {'size': 3, 'hash': hashlib.sha256(b'abc').hexdigest()},
                     {'size': 0, 'hash': hashlib.sha256(b'').hexdigest()}]}]}
        raw = b'ADB.pckg' + block(0, b'signed metadata') + block(2, struct.pack('<II', 2, 2) + b'abc')
        digest = hashlib.sha256(b'signed metadata').hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'package.apk'
            path.write_bytes(raw)
            tool.verify_payload(path, metadata, digest)
            with self.assertRaisesRegex(RuntimeError, 'metadata hash mismatch'):
                tool.verify_payload(path, metadata, '0' * 64)
            metadata['paths'][1]['files'][2]['hash'] = '0' * 64
            with self.assertRaisesRegex(RuntimeError, 'Empty-file hash mismatch'):
                tool.verify_payload(path, metadata, digest)
            metadata['paths'][1]['files'][2]['hash'] = hashlib.sha256(b'').hexdigest()
            path.write_bytes(raw.replace(b'abc', b'abd'))
            with self.assertRaisesRegex(RuntimeError, 'Payload hash/length mismatch'):
                tool.verify_payload(path, metadata, digest)
            path.write_bytes(raw[:8] + block(0, b'signed metadata'))
            with self.assertRaisesRegex(RuntimeError, 'Missing ADB'):
                tool.verify_payload(path, metadata, digest)


@unittest.skipUnless(os.environ.get('N1_TEST_APK'), 'set N1_TEST_APK for signed current-input integration tests')
class CurrentInputsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.profile = self.root / 'config/n1-stable'
        self.profile.mkdir(parents=True)
        (self.profile / 'packages.txt').write_text('tailscale\nluci-base\nluci-app-openclash\n')
        (self.profile / 'openclash-offline-init.patch').write_text('fixture')
        for name in ('etc/fstab', 'etc/config/fstab'):
            path = self.root / 'make-openwrt/openwrt-files/common-files' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture')
        self.apk = Path(os.environ['N1_TEST_APK'])
        self.keys = self.root / 'trusted'
        self.keys.mkdir()
        self.private = self.root / 'generated-test-key.pem'
        tool.command('openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', self.private)
        self.public = self.keys / 'fixture.pem'
        self.public.write_text(tool.command('openssl', 'ec', '-in', self.private, '-pubout'))
        self.local = self.root / 'local'
        self.local.mkdir()
        for name in ('base-files', 'libc', 'kernel', 'luci-app-openclash'):
            self.package(self.local, name, '1', name)
        self.index(self.local)
        self.feed = self.root / 'feed'
        self.feed.mkdir()
        self.package(self.feed, 'tailscale', '1.104.1-r1', 'old daemon')
        self.package(self.feed, 'luci-base', '26.1', 'old UI')
        self.index(self.feed)
        baseline = [{'name': name, 'version': version, 'sha256': tool.sha(self.feed / f'{name}-{version}.apk')}
                    for name, version in [('tailscale', '1.104.1-r1'), ('luci-base', '26.1')]]
        tool.save(self.profile / 'official-apks.lock.json', baseline)
        self.indexes = []
        for i, suffix in enumerate(tool.OFFICIAL_FEEDS):
            path = self.profile / f'indexes/{i}/packages.adb'
            path.parent.mkdir(parents=True)
            shutil.copy2(self.feed / 'packages.adb', path)
            self.indexes.append({'file': f'indexes/{i}/packages.adb',
                'url': f'https://downloads.openwrt.org/releases/{tool.build.LOCK["openwrt"]}/{suffix}/packages.adb',
                'sha256': tool.sha(path)})
        tool.save(self.profile / 'official-indexes.lock.json', self.indexes)
        (self.feed / 'tailscale-1.104.1-r1.apk').unlink()
        self.package(self.feed, 'tailscale', '1.104.6-r1', 'new daemon', 'helper=2')
        self.package(self.feed, 'helper', '2', 'new dependency')
        self.package(self.feed, 'luci-base', '26.1', 'rebuilt UI')
        self.index(self.feed)
        self.world = self.root / 'world'
        self.world.write_text('base-files=1\nlibc=1\nkernel=1\n')
        self.args = argparse.Namespace(imagebuilder=self.root, cache=self.root / 'empty-cache',
            local_repo=self.local, local_public_key=self.public, world=self.world, feed_dir=None)
        self.work = self.root / 'work'
        self.work.mkdir()
        for attribute, value in [('HERE', self.profile), ('REPO', self.root)]:
            patcher = patch.object(tool, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def package(self, directory, name, version, payload, depends=None):
        files = self.root / 'files' / name
        files.mkdir(parents=True, exist_ok=True)
        (files / name).write_text(payload)
        args = [self.apk, 'mkpkg', '--sign-key', self.private, '--files', files,
                '--info', 'name:' + name, '--info', 'version:' + version,
                '--info', 'arch:aarch64_generic', '--output', directory / f'{name}-{version}.apk']
        if depends:
            args += ['--info', 'depends:' + depends]
        tool.command(*args)

    def index(self, directory):
        tool.command(self.apk, '--keys-dir', self.keys, 'mkndx', '--sign-key', self.private,
                     '--output', directory / 'packages.adb', *sorted(directory.glob('*.apk')))

    def transport(self, url, path):
        shutil.copy2(self.feed / url.rsplit('/', 1)[1], path)

    def audit(self, transport=None):
        def host(ib, cache, work):
            keys = work / 'official-keys'
            shutil.copytree(self.keys, keys)
            return self.apk, keys
        with patch.object(tool, 'prepare_host', side_effect=host), \
                patch.object(tool, 'download', side_effect=transport or self.transport):
            return tool.audit(self.args, self.work, current=True)

    def test_current_inputs_accept_rebuild_upgrade_and_new_dependency_without_old_cache_or_lock_writes(self):
        before = tool.fingerprint()
        report = self.audit()
        self.assertEqual(report['blockers'], [])
        self.assertEqual(report['selected']['tailscale'], '1.104.6-r1')
        self.assertEqual(report['selected']['helper'], '2')
        self.assertEqual({p['name']: p['category'] for p in report['packages']},
                         {'tailscale': 'version-changed', 'luci-base': 'same-version-content-changed', 'helper': 'added'})
        tool.verify_candidate(self.work, report)
        root = self.work / 'installed'
        tool.new_root(root)
        tool.command(*tool.apk_base(self.apk, root, self.work / 'keys', self.work / 'repositories'),
                     'add', '--initdb', '--usermode', '--no-scripts', *report['world'])
        self.assertEqual(tool.check_installed(root, report)['tailscale'], '1.104.6-r1')
        self.assertEqual((root / 'tailscale').read_text(), 'new daemon')
        self.assertEqual((root / 'luci-base').read_text(), 'rebuilt UI')
        self.assertEqual(tool.fingerprint(), before)
        with self.assertRaisesRegex(RuntimeError, 'separate comparison review'):
            tool.verify_review(self.work, tool.sha(self.work / 'review.json'), True, True)
        candidate = self.work / 'profile/indexes/0/luci-base-26.1.apk'
        candidate.write_bytes(b'replaced after selection')
        with self.assertRaisesRegex(RuntimeError, 'candidate changed'):
            tool.verify_candidate(self.work, report)

    def test_current_inputs_reject_invalid_signature_and_unapproved_feed(self):
        unknown_key = self.root / 'untrusted-test-key.pem'
        tool.command('openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', unknown_key)
        untrusted_index = self.root / 'untrusted.adb'
        tool.command(self.apk, '--keys-dir', self.keys, 'mkndx', '--sign-key', unknown_key,
                     '--output', untrusted_index, *sorted(self.feed.glob('*.apk')))
        def corrupt(url, path):
            self.transport(url, path)
            if path.name == 'packages.adb':
                shutil.copy2(untrusted_index, path)
        with self.assertRaisesRegex(RuntimeError, 'signature|UNTRUSTED'):
            self.audit(corrupt)
        self.indexes[0]['url'] = 'https://unapproved.example/packages.adb'
        tool.save(self.profile / 'official-indexes.lock.json', self.indexes)
        with self.assertRaisesRegex(RuntimeError, 'approved release/target/architecture'):
            tool.check_feeds(self.indexes)

    def test_current_inputs_reject_mismatched_payload_and_index_replacement_race(self):
        def wrong_package(url, path):
            self.transport(url, path)
            if url.endswith('/luci-base-26.1.apk'):
                shutil.copy2(self.feed / 'helper-2.apk', path)
        report = self.audit(wrong_package)
        self.assertTrue(any('luci-base' in blocker for blocker in report['blockers']))
        shutil.rmtree(self.work)
        self.work.mkdir()
        calls = 0
        def racing(url, path):
            nonlocal calls
            self.transport(url, path)
            if url.endswith('/packages.adb'):
                calls += 1
                if calls > 5:
                    shutil.copy2(self.profile / 'indexes/0/packages.adb', path)
        with self.assertRaisesRegex(RuntimeError, 'index changed during acquisition'):
            self.audit(racing)

    def test_current_inputs_reject_dependency_conflicts_and_missing_required_package(self):
        self.package(self.feed, 'tailscale', '1.104.6-r1', 'conflict', 'helper=3')
        self.index(self.feed)
        with self.assertRaisesRegex(RuntimeError, 'helper'):
            self.audit()
        shutil.rmtree(self.work)
        self.work.mkdir()
        (self.profile / 'packages.txt').write_text('missing-required-package\n')
        with self.assertRaisesRegex(RuntimeError, 'missing-required-package'):
            self.audit()

    def test_current_inputs_keep_pinned_toolbox_and_reject_excluded_transitive_apps(self):
        for name in ('luci-app-amlogic', 'luci-i18n-amlogic-zh-cn'):
            self.package(self.local, name, '1', name)
        self.index(self.local)
        with (self.profile / 'packages.txt').open('a') as stream:
            stream.write('luci-app-amlogic\nluci-i18n-amlogic-zh-cn\n-dockerd\n')
        report = self.audit()
        self.assertEqual(report['selected']['luci-app-amlogic'], '1')
        self.assertEqual(report['selected']['luci-i18n-amlogic-zh-cn'], '1')
        shutil.rmtree(self.work)
        self.work.mkdir()
        self.package(self.feed, 'helper', '2', 'excluded dependency', 'dockerd=1')
        self.package(self.feed, 'dockerd', '1', 'unwanted daemon')
        self.index(self.feed)
        with self.assertRaisesRegex(RuntimeError, 'Excluded applications.*dockerd'):
            self.audit()


if __name__ == '__main__':
    unittest.main()
