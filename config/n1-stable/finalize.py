#!/usr/bin/env python3
"""Finalize a mounted N1 image tree; never opens a block device or runs target code."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def configure_system(root):
    (root / 'etc/config/system').write_text(
        "config system\n\toption hostname 'n1'\n\toption timezone 'CST-8'\n"
        "\toption zonename 'Asia/Shanghai'\n\nconfig timeserver 'ntp'\n"
        "\toption enabled '1'\n\toption enable_server '0'\n"
        "\tlist server '0.openwrt.pool.ntp.org'\n\tlist server '1.openwrt.pool.ntp.org'\n")


def configure_ntp(root):
    init = root / 'etc/init.d/sysntpd'
    text = init.read_text()
    dependency = '\tprocd_set_param file /etc/resolv.conf\n'
    if dependency in text:
        return
    anchor = '\tprocd_set_param respawn\n'
    if text.count(anchor) != 1:
        raise RuntimeError('Unexpected sysntpd init script; review resolver dependency patch')
    # Interface events already reload sysntpd. Let procd detect DNS content
    # changes and recreate the jail instead of keeping an obsolete bind mount.
    init.write_text(text.replace(anchor, dependency + anchor))


def configure_openclash(root):
    path = root / 'etc/config/openclash'
    prefix, marker, text = path.read_text().partition("config openclash 'config'\n")
    if not marker or prefix.strip():
        raise RuntimeError('Unexpected OpenClash config layout')
    section, separator, rest = (marker + text).partition('\nconfig ')
    section = re.sub(r'(?m)^[ \t]*option lan_interface_name[ \t]+[^\n]*\n?', '', section)
    section, count = re.subn(r'(?m)^([ \t]*)option enable [^\n]*$',
                             r"\1option enable '0'\n\1option lan_interface_name 'eth0'", section)
    if count != 1:
        raise RuntimeError('Expected one OpenClash enable option')
    path.write_text(prefix + section + separator + rest)


def configure_dnsmasq(root):
    # Factory baseline, not a snapshot of OpenClash's running DNS takeover.
    # Keep odhcpd's named section so its first-boot defaults do not rewrite LAN.
    (root / 'etc/config/dhcp').write_text("""config dnsmasq
	option domainneeded '1'
	option boguspriv '1'
	option filterwin2k '0'
	option localise_queries '1'
	option rebind_protection '1'
	option rebind_localhost '1'
	option local '/lan/'
	option domain 'lan'
	option expandhosts '1'
	option nonegcache '0'
	option cachesize '0'
	option authoritative '1'
	option readethers '1'
	option leasefile '/tmp/dhcp.leases'
	option resolvfile '/tmp/resolv.conf.d/resolv.conf.auto'
	option noresolv '0'
	option localuse '1'
	option cachelocal '1'
	option nonwildcard '1'
	option localservice '1'
	option ednspacket_max '1232'
	option filter_aaaa '0'
	option filter_a '0'
	list interface 'loopback'
	list listen_address '127.0.0.1'
	list listen_address '::1'

config dhcp 'lan'
	option interface 'lan'
	option ignore '1'
	option dhcpv4 'disabled'
	option dhcpv6 'disabled'
	option ra 'disabled'

config dhcp 'wan'
	option interface 'wan'
	option ignore '1'
	option dhcpv4 'disabled'
	option dhcpv6 'disabled'
	option ra 'disabled'

config odhcpd 'odhcpd'
	option maindhcp '0'
	option leasefile '/tmp/odhcpd.leases'
	option leasetrigger '/usr/sbin/odhcpd-update'
	option loglevel '4'
	option piodir '/tmp/odhcpd-piodir'
	option hostsdir '/tmp/hosts'
""")
    # The pinned OpenWrt 25.12.6 dnsmasq init declares START=19, no STOP.
    link = root / 'etc/rc.d/S19dnsmasq'
    remove(link)
    link.symlink_to('../init.d/dnsmasq')


def configure_module_autoload(root, boot, locked):
    autoload = root / 'etc/modules.d'
    for path in autoload.iterdir():
        remove(path)
    (autoload / '50-n1-netfilter').write_text(''.join(p['name'] + '\n' for p in locked))
    config = set((boot / 'config-6.12.120-ophub').read_text().splitlines())
    for name, symbol in (('02-crypto-hash', 'CRYPTO_HASH'),
                         ('04-crypto-crc32c', 'CRYPTO_CRC32C'),
                         ('30-fs-btrfs', 'BTRFS_FS'), ('30-fs-vfat', 'VFAT_FS')):
        path = root / 'etc/modules-boot.d' / name
        if (path.is_symlink() and not path.exists()
                and path.readlink() == Path('../modules.d') / name):
            if f'CONFIG_{symbol}=y' not in config:
                raise RuntimeError(f'Cannot remove {name}: {symbol} is not built in')
            path.unlink()


def finalize(root, boot, uuid, stage):
    if root.resolve() == Path('/') or not (root / 'etc/openwrt_release').is_file():
        raise RuntimeError('Expected an extracted OpenWrt image tree, not the host root')
    public = os.environ.get('N1_SSH_PUBLIC_KEY', '').strip()
    if '\n' in public or '\r' in public or not public.startswith('ssh-ed25519 '):
        raise RuntimeError('Supply one OpenSSH ed25519 public key; no private keys/passwords')
    blob = base64.b64decode(public.split()[1], validate=True)
    if len(blob) != 51 or blob[:19] != b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20':
        raise RuntimeError('Invalid ed25519 public key encoding')
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', uuid):
        raise RuntimeError('Invalid ROOTFS UUID')
    provenance = root / 'usr/share/n1-build'
    provenance.mkdir(parents=True, exist_ok=True)
    if (stage / 'provenance').exists():
        shutil.copytree(stage / 'provenance', provenance, dirs_exist_ok=True)
    # This is explicitly the PRE kernel-swap build record, not a runtime database.
    if (root / 'lib/apk/db/installed').exists():
        shutil.copy2(root / 'lib/apk/db/installed', provenance / 'pre-kernel-swap-apk-installed.txt')
    for path in ('lib/apk', 'etc/apk', 'usr/bin/apk', 'usr/lib/opkg', 'etc/opkg',
                 'usr/bin/opkg', 'usr/libexec/package-manager-call', 'usr/share/n1-local-repo',
                 'lib/upgrade', 'sbin/sysupgrade', 'sbin/firstboot', 'sbin/jffs2reset',
                 'lib/u-boot', 'etc/custom_service', 'etc/uci-defaults/99-n1',
                 'etc/config/amlogic', 'etc/model_database.conf', 'etc/model_database.txt',
                 'etc/profile.d/30-sysinfo.sh', 'lib/firmware', 'etc/modprobe.d',
                 'root/.todo_rootfs_resize'):
        remove(root / path)
    for path in (root / 'usr/sbin').glob('openwrt-*'):
        remove(path)
    for name in ('ampart', 'armbian-install', 'ddbr'):
        for directory in ('usr/sbin', 'usr/bin', 'sbin'):
            remove(root / directory / name)
    (root / 'etc/rc.local').write_text('#!/bin/sh\nexit 0\n')
    inittab = root / 'etc/inittab'
    inittab.write_text(inittab.read_text().replace('ttyAMA0', 'ttyAML0').replace('ttyS0', 'tty0'))
    # Preserve required base-service links, remove opt-in proxy/VPN autostart.
    for path in (root / 'etc/rc.d').iterdir():
        if path.name[3:] in {'openclash', 'tailscale', 'fstrim', 'odhcpd'}:
            remove(path)
    for service in ('openclash', 'tailscale'):
        if any(p.name.endswith(service) for p in (root / 'etc/rc.d').iterdir()):
            raise RuntimeError(f'Unexpected {service} autostart')
    # BusyBox NTP is deliberately retained; no DHCP server or default static IP.
    (root / 'etc/config/network').write_text("config interface 'loopback'\n\toption device 'lo'\n\toption proto 'static'\n\toption ipaddr '127.0.0.1'\n\toption netmask '255.0.0.0'\n\nconfig interface 'lan'\n\toption device 'eth0'\n\toption proto 'dhcp'\n")
    (root / 'etc/config/dropbear').write_text("config dropbear\n\toption PasswordAuth 'off'\n\toption RootPasswordAuth 'off'\n\toption Interface 'lan'\n")
    (root / 'etc/dropbear').mkdir(exist_ok=True)
    (root / 'etc/dropbear/authorized_keys').write_text(public + '\n')
    (root / 'etc/dropbear/authorized_keys').chmod(0o600)
    shadow = root / 'etc/shadow'
    shadow.write_text(re.sub(r'^root:[^:]*:', 'root:!:', shadow.read_text(), count=1, flags=re.M))
    shadow.chmod(0o600)
    # Root password is locked: set it over key-authenticated SSH before LuCI login.
    configure_system(root)
    configure_ntp(root)
    configure_dnsmasq(root)
    configure_openclash(root)
    core = root / 'etc/openclash/core/clash_meta'
    core.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(stage / 'mihomo', core)
    core.chmod(0o755)
    for path in ('etc/fstab', 'etc/config/fstab'):
        p = root / path
        text = p.read_text().replace('LABEL=ROOTFS', 'UUID=' + uuid)
        text = text.replace("option label 'ROOTFS'", f"option uuid '{uuid}'")
        text = text.replace("option anon_mount '1'", "option anon_mount '0'")
        text = text.replace("option auto_mount '1'", "option auto_mount '0'")
        text = text.replace("option enabled_fsck '1'", "option enabled_fsck '0'")
        p.write_text(text)
    for command in ('depmod', 'insmod', 'lsmod', 'modinfo', 'modprobe', 'rmmod'):
        remove(root / 'sbin' / command)
        (root / 'sbin' / command).symlink_to('kmod')
    release = '6.12.120-ophub'
    modules = root / 'lib/modules' / release
    locked = json.loads((HERE / 'modules.lock.json').read_text(encoding='utf-8-sig'))
    keep = {p['file']: p for p in locked}
    for path in modules.rglob('*.ko'):
        if path.is_symlink() or str(path.relative_to(modules)) not in keep:
            remove(path)
    for file, item in keep.items():
        p = modules / file
        if hashlib.sha256(p.read_bytes()).hexdigest() != item['sha256']:
            raise RuntimeError('Module payload mismatch: ' + file)
    builtin = (modules / 'modules.builtin').read_text()
    if hashlib.sha256(builtin.encode()).hexdigest() != '5c9fbe083e972705e131311d000b9b5f600929a2da370a182129bc6beef0f25a':
        raise RuntimeError('Kernel builtin metadata mismatch')
    (modules / 'modules.order').write_text(''.join(file + '\n' for file in keep))
    subprocess.run(['depmod', '-b', str(root), release], check=True)
    configure_module_autoload(root, boot, locked)
    dtb = boot / 'dtb/amlogic/meson-gxl-s905d-phicomm-n1.dtb'
    if not dtb.is_file():
        raise RuntimeError('N1 DTB missing')
    for path in (boot / 'dtb/amlogic').iterdir():
        if path != dtb:
            remove(path)
    uenv = boot / 'uEnv.txt'
    text = uenv.read_text()
    for token in (' fsck.fix=yes', ' fsck.repair=yes'):
        text = text.replace(token, '')
    uenv.write_text(text)
    for name in ('aml_autoscript', 'aml_autoscript.cmd', 'u-boot.usb', 'u-boot.sd'):
        # Do not change the box's persistent boot environment automatically.
        remove(boot / name)
    for p in HERE.glob('*.lock.json'):
        shutil.copy2(p, provenance / p.name)
    shutil.copy2(HERE / 'packages.txt', provenance / 'packages.txt')
    record = {'kernel': release, 'modules': locked, 'runtime_package_manager': False,
              'update_policy': 'rebuild whole image; no official kmod installation',
              'initial_network': 'DHCP client on eth0; no DHCP server',
              'initial_auth': 'ed25519 SSH key only; root password locked',
              'sysntpd_sha256': hashlib.sha256((root / 'etc/init.d/sysntpd').read_bytes()).hexdigest(),
              'payload_sha256': {str(p.relative_to(boot)):
                                 hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in (dtb, boot / 'zImage', boot / 'uInitrd')},
              'mihomo_sha256': hashlib.sha256(core.read_bytes()).hexdigest(),
              'unverified': ['N1 boot', 'ARM module loading', 'OpenClash/Tailscale traffic']}
    (provenance / 'final-image.json').write_text(json.dumps(record, indent=2) + '\n')
    (root / 'etc/n1-release').write_text('OpenWrt 25.12.6 / ophub 6.12.120 / N1\nWhole-image rebuild updates only\n')
    target = stage / 'provenance'
    target.mkdir(exist_ok=True)
    shutil.copytree(provenance, target, dirs_exist_ok=True)
    if (root / 'usr/bin/apk').exists() or (root / 'root/.todo_rootfs_resize').exists():
        raise RuntimeError('Unsafe runtime updater or partition trigger remains')
    print(f'PASS: N1 finalizer retained {len(locked)} verified modules; opt-in services disabled')


if __name__ == '__main__':
    finalize(*(Path(p) if i != 2 else p for i, p in enumerate(sys.argv[1:])))
