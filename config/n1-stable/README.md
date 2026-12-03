# N1 stable upstream-compatible image

Preparation branch based on ophub/amlogic-s9xxx-openwrt commit
`30551662cadb27d89c92e4f470337fff5d7d30ab`. This is not official OpenWrt
N1 hardware support. The userspace is supported OpenWrt 25.12.6; the N1 kernel
is fixed at ophub 6.12.120, accepting the current official same-version rebuild.
No new image has been built or boot-tested in this local implementation phase.

## Native upgrade profile (2026-12-03)

The current profile supersedes the historical slim profile below: retain native
ophub rootfs setup, first-boot P3/P4 expansion, full matching module tree, APK,
the complete pinned 晶晨宝盒 and its Chinese translation. Keep LuCI/SSH, WoL,
OpenClash/mihomo, Tailscale and DNS. Explicitly exclude Docker/container apps,
DDNS, FRP, UPnP, ttyd, CoreMark and unused wireless/cellular/dial-up frontends.
The signed solver checks exclusions again after resolving dependencies.

This route requires the already accepted initial reflash/migration from the old
two-partition slim installation. It does not retrofit that disk in place.
There is no new N1-only updater, rollback layer or snapshot retention system.
Upstream's own dual-root/initial etc snapshot behavior is retained, not presented
as a crash-safe A/B design. See [UPGRADE.md](UPGRADE.md) for native USB upgrade,
configuration retention and safety boundaries.

The native firmware selector defaults to this fork and the dedicated tag keyword
`n1-stable-25.12.6-`, never the generic ophub release series. This workflow uploads
artifacts only; it does **not** publish GitHub Releases. Until separately reviewed
N1 images are published to that series, online selection should find no matching
image; no generic fallback is added. The complete original UI still allows an
administrator to change repository/tag or upload another image. This is a safe
default, **not** mandatory image authentication or a restricted updater.

Keep the native backup checkbox enabled. A selective `amlogic_backup_list.conf`
preserves network/SSH configuration and host keys, root password, OpenClash UCI,
subscriptions/custom/provider data, Tailscale UCI/state and custom firewall/cron
files. It excludes the old APK database, program/core binaries, fstab and a broad
old `/etc` or `/etc/config` restore. The list is a file copy contract, not semantic
configuration migration. Native service-state restoration and nonstandard state
paths still need acceptance testing; this is not a zero-touch upgrade guarantee.

**Do not use blanket `apk upgrade` or install official kernel/kmod packages.**
The retained APK database describes the official pre-swap 6.12.112 kernel, not
the running ophub 6.12.120 ABI. Full modules come from the same authenticated
ophub archive, with independent N1 requirements still checked. Kernel-only update,
eMMC installation and toolbox self-update remain original upstream capabilities,
not validated N1 operations: do not use them as part of the whole-image path.
Self-update's upstream `--allow-untrusted --force-overwrite` can also discard the
local no-Docker patch; only initial SDK packaging uses the strict signed path.

Local validation: 33 regressions passed with the real host APK; current official
acquisition resolved and authenticated 281 packages (275 official, 3 bundled,
3 locally built). Final-source offline replay/strict no-script installation and
the full finalizer passed with 2,907 matching modules, unchanged native tools/APK
and boot payloads, and preserved current-build userspace provenance. A synthetic
selective tar restore retained 11 identity/config/rule files without overwriting
5 new-system files. Installed LuCI JS/menu/ACL received syntax/static checks only;
no live page/RPC, target scripts, complete image, disk, boot or N1 upgrade was tested.
Detailed evidence and the remaining acceptance order are in [UPGRADE.md](UPGRADE.md).

## Current official userspace policy

The user's manual **Run workflow** accepts the current official package versions,
same-version rebuilds and dependency/script changes required by that build. No
per-build historical APK SHA/version/metadata approval is needed. The boundary is
OpenWrt 25.12.6, armsr/armv8, aarch64_generic and the five explicit official feeds
in `userspace.py`; no cross-release upgrade, arbitrary mirror or extra feed is
selected. ImageBuilder/SDK, OpenClash 0.48.002 source/patch, mihomo v1.19.34,
source-feed archives, toolbox source and bootloader inputs stay pinned. The three
ImageBuilder bundled packages and locally signed OpenClash/toolbox/translation
are not replaced by official feeds.

`build.py` uses the same `userspace.py` acquisition/signature/payload/solver path
as local checking. It derives the world from the pinned ImageBuilder's own
`BUILD_PACKAGES` with the existing N1 selection/exclusions. Each current index is
verified using the archive-authenticated OpenWrt key, each selected APK's indexed
metadata and every regular payload hash/length are checked, and all five indexes
are downloaded again after acquisition. Any movement fails rather than mixing
input sets or retrying with different versions. Required-package absence,
dependency conflicts, untrusted sources, ambiguous inputs and integrity failures
still stop the build. Official kmods may follow this solver but are replaced by
the independently checked full 6.12.120 ophub module tree; N1 checks remain.

Installation/packaging then uses only the verified local repositories in the
existing no-external-network namespace, with signatures enabled. Frozen inputs
and exact installed names/versions are rechecked before image assembly. Per-build
`official-userspace.json`, `official-apks.lock.json` and `official-indexes.lock.json`
record actual selection, sources/digests and differences from repository baselines.
Committed locks/indexes are not rewritten. Those baselines are optional maintenance,
not current-build acceptance gates. Different days can produce different userspace
bytes from the same checkout; this is traceable, not bit-for-bit reproducible.
Manual workflow acceptance does not authorize an agent to dispatch/re-run Actions,
commit/push or operate N1. Signatures/host checks do not establish ARM runtime or
boot/network compatibility.

## Fixed-version current official kernel policy

Production builds select only `ophub/kernel`, tag `kernel_stable`, asset
`6.12.120.tar.gz`. They do not upgrade versions/branches or fall back to another
kernel. A same-name official rebuild is accepted if its integrity and independent
N1 compatibility checks pass; a changed historical SHA alone no longer blocks it.

`kernel.py` checks fresh GitHub release metadata and requires the official asset
ID, name, URL, uploaded state, positive size and SHA-256 digest. It verifies the
downloaded bytes, then rereads both release and individual asset metadata to
reject replacement/in-place update races. Missing digest, API failure/rate limit,
disagreement or corruption fails closed. The cache is addressed by asset ID and
digest; a stale flat version-named cache is never used as a current asset.

All six internal archive checksums and the fixed-version layout must match.
One archive supplies kernel/config/System.map/initrd/DTB/modules/builtin metadata.
Independent checks retain N1/S905D DTB identity, required storage/Ethernet/USB/MMC/
filesystem/watchdog/networking builtins, AArch64 image and version, embedded config
equality, ramdisk header/data CRC and matching raw initrd, initramfs init/module
release, and the reviewed 35-module path/name/dependency closure and vermagic.
Per-build hashes are generated only after these checks; finalization rechecks
staged bytes and runs depmod with that archive's System.map, rejecting unknown
symbols. A coherent hash manifest is not itself proof of hardware compatibility.

Provenance `kernel-build.json` records the actual API asset ID/timestamps/digest,
outer and inner hashes, actual module/builtin/boot hashes and archive/module changes
from the reviewed baseline. `final-image.json` records the retained module and boot
hashes. Formal locks are not automatically rewritten. **The same checkout on
different days may produce different kernel bytes.** GitHub HTTPS/API digest is
the trust boundary, not an independent author signature or runtime ABI proof.

The old kernel hashes in `inputs.lock.json` and `modules.lock.json` remain audit
baselines; module names, paths and dependencies remain independent policy.
Explicitly approved userspace-only offline validation still uses the strict
hash-pinned historical kernel and labels its manifest as an offline baseline.
It neither refreshes the production kernel nor changes current-build authorization.

Historical slim-profile validation checked official asset `822034254`, 117608115 bytes, SHA-256
`b82aedcbc70854809db627139404578db6b264b0504b524fc224aaaa87bb444b`.
It differs from the historical archive while this rebuild's 35 retained module
hashes remain unchanged. Real strict offline installation of 167 packages and
the full finalizer passed with this kernel and, separately, the historical
userspace-validation kernel; both retained 35 modules and unchanged boot hashes.
All 27 regressions passed, including the real-host APK solver. Local full-build
and offline-current-asset attempts were rejected as intended. These checks use
representative boot/service links and no target scripts/ARM execution, mounts,
complete image packaging or device testing; they are not boot/runtime ABI proof.

### Historical 6.12.120 baseline review

The `ophub/kernel` `kernel_stable` asset `815553868` was downloaded and checked
against its GitHub digest: `6.12.120.tar.gz`, 116604324 bytes, SHA-256
`f319eb11c9610d67dac0f04e6d3f4e2e29eb5b943b0c73e6ead8998f738f0ff2`.
Its six embedded archive checksums passed. The N1 DTB is byte-identical to the
original locked 6.12.119 DTB; the kernel, initrd and all 35 retained modules are
new inputs. Their paths and dependencies remain unchanged. The new
`modules.builtin` SHA-256 is
`5c9fbe083e972705e131311d000b9b5f600929a2da370a182129bc6beef0f25a`.
This historical coordinated lock update predates the current policy above.
Production now derives matching per-build hashes from one verified archive;
never mix payloads from separate archives or bypass an integrity failure.

Static checks of the actual 35-module subset passed `depmod` with the candidate
`System.map` and `modprobe --show-depends`; no target modules were loaded.
Required storage, Ethernet, filesystem and proxy-routing configuration remains
available, including the four builtins required by the boot-link checks.
All 10 existing regressions passed. The full finalizer also passed in a disposable
extracted-files fixture using the actual candidate kernel/modules/DTB/initrd,
representative userspace files and a synthetic public SSH key. It retained 35
verified modules and unchanged boot hashes; corrupted module/builtin payloads
and a non-builtin Btrfs boot-link removal were rejected. Offline fetch accepted
the audited archive and rejected a changed byte, the old 6.12.119 archive under
the new filename and a missing cache. No target binaries or modules were run.
The upstream initrd is not slimmed: it contains 534 modules, versus 533 in the
original 6.12.119 initrd, and changed libexpat/fontconfig-cache payloads as well.
Its startup scripts are unchanged. This update does not rebuild or trim initrd,
change bootloader inputs, upgrade other userspace locks or move to 6.18.
The current work is local source/lock preparation, not a new image build or N1
acceptance test. Full packaging, ARM module loading, boot and network behavior
remain unverified. Matching version strings and static dependency checks are not
runtime ABI proof; future integrity or N1 compatibility failures still stop the
build, even if GitHub authenticates a same-name replacement.

## Userspace input review, 2026-12-01

All five official feeds and all 163 locked APKs were checked against freshly
downloaded inputs. The base, LuCI and packages indexes changed; target and kmods
indexes did not. Every index passed the pinned ImageBuilder's OpenWrt public-key
verification. Each APK's metadata SHA-256 matched its signed index, and every
regular-file payload matched the metadata. The selected closure remains 167
packages: 163 official APKs, three ImageBuilder inputs and local OpenClash.

There are 25 changed APKs: six base packages, 18 LuCI-feed packages and Tailscale.
dnsmasq-full moves from 2.93-r2 to r4, with upstream security/cache fixes; its
init script, configuration, dependencies and installation scripts are unchanged.
Fifteen LuCI packages move to 26.331.75246~a3a5e96 on the same openwrt-25.12
branch. Apart from version/cache tags, the only LuCI file behavior change adds
the wireless DFS-exclusion option, not used by this wired N1 profile. Tailscale
remains 1.104.1-r1; its code section is unchanged, with build-note/comment changes.
All changed packages retain their dependency requirements, scripts, triggers,
permissions and links; dnsmasq's provided version changes to match r4.

The existing strict fetch and installation paths need no override. Obsolete
vendored LuCI APKs and their snapshot references are removed; every refreshed
package is available at its exact official URL. Existing loopback-only DNS,
disabled DHCP/RA and opt-in proxy/VPN startup policies are unchanged. Kernel
6.12.120, ImageBuilder/SDK/source locks and boot inputs are not part of this refresh.

Strict offline installation passed with signatures and checksums enabled and
scripts disabled. The full finalizer also passed on that actual installed tree
with the real locked kernel/modules/boot payloads and mihomo, plus a synthetic
public SSH key and representative boot/service links. It verified all 35 modules,
preserved boot hashes and generated the unchanged DNS/network/startup policies.
All 10 existing regressions passed. Negative controls rejected an old APK under
the new cache name, an altered signed index and an old payload against the new
index. No full image, target package scripts, ARM daemon behavior, LuCI rendering,
boot or live traffic is validated by this local audit. This refresh is local only;
commit/push and manual CI remain separately authorized.

## Scope and changes

- Keep LuCI, SSH, BusyBox NTP, OpenClash 0.48.002 and its APK dependencies,
  mihomo v1.19.34, Tailscale, firewall4/nftables and required kernel modules.
- Resolve normal APK dependencies with signatures enabled, then use ophub's
  image-file partitioning/boot assembly. A three-line upstream hook selects
  the N1 policy; it replaces moving dependency downloads but retains original
  rootfs/first-boot setup and applies N1 defaults before the native reset snapshot.
- Select the `generic` profile's `rootfs`/`targz` entry from generated
  `profiles.json`, checking the target, release and payload hash. ImageBuilder
  produces both a global tarball and a device tarball; do not glob/pick the first.
- Official packages are fetched from the current approved feeds and hashed per
  build. Their original current signed indexes are verified and frozen; installation authenticates package
  contents against those indexes, including payloads without individual signatures.
  The SDK builds OpenClash, the original toolbox and its Chinese translation from pinned source, signing
  directly in `apk mkpkg`; `NO_DEPS=1` skips recursive *compilation*, not
  dependency checking. No runtime installation uses `allow-untrusted`.
- Apply the tracked `openclash-offline-init.patch` before the SDK build. During
  offline enable/disable, retain START/STOP metadata but return before sourcing
  target-only runtime helpers. Actual target startup is unchanged. ImageBuilder
  runs without external networking; only loopback is enabled for fakeroot IPC.
  Provenance records the patch hash and selected rootfs name/hash.
- The official ImageBuilder's three bundled unsigned packages are authenticated
  by its archive's signed release manifest. Its normal index-generation-only
  `mkndx --allow-untrusted` exception is retained; the generated index is signed
  and verified. Global `CONFIG_SIGNATURE_CHECK=y` is required.
- No custom kernel capability repository or fabricated APK provides. Retain APK
  and LuCI package management with the explicit kernel ABI limitation above.
  Preserve the original **pre-kernel-swap** package database as a build record,
  and separately record final kernel/module hashes.
- Retain the full matching ophub rootfs module tree and native DTB handling.
  The independent 35-module N1/proxy requirement is a minimum assertion, not a
  pruning list. Verify all retained module bytes, ELF metadata and vermagic;
  depmod rejects unknown symbols. The initrd keeps its own matching module set.
- Remove only the four reviewed dangling `modules-boot.d` links for crypto hash,
  CRC32C, Btrfs and VFAT after checking their pinned kernel configuration is `y`.
  Preserve other boot entries and the verified netfilter module autoload list.
- Declare `/etc/resolv.conf` as a procd file dependency for sysntpd. Existing
  interface-event reloads then restart the jailed daemon when DNS content changes,
  refreshing its resolver bind mount after netifd's atomic replacement. Identical
  content does not restart it. Keep the jail, capabilities, NTP sources and timezone;
  do not work around stale DNS with fixed server IPs or unconditional restarts.
- Set the factory system timezone to UTC+8: `zonename='Asia/Shanghai'` and
  `timezone='CST-8'` (POSIX reverses the sign; `CST+8` would mean UTC-8).
  Keep hostname `n1`, NTP enabled, NTP serving disabled and both existing pool
  servers unchanged. This affects newly built firmware, not an already running N1.
- Set OpenClash's `lan_interface_name` to `eth0`, matching this image's DHCP-client
  device. Version 0.48.002's default address pipeline can return an empty static
  UCI address without reaching its runtime fallback. Do not add a static LAN IP
  to work around this. New images still ship with OpenClash disabled; changing the
  interface default does not authorize proxy startup or validate forwarding.
- Enable dnsmasq at boot as a loopback-only DNS forwarder with caching disabled.
  Explicitly disable DHCPv4, DHCPv6 and RA on LAN/WAN; odhcpd remains disabled.
  Keep automatic direct upstream DNS as the factory baseline, not a running
  OpenClash takeover snapshot. Details and the reboot limitation are below.
- Keep native toolbox/update/backup/partition/startup tools. Do not add Docker,
  NFS/Samba, ttyd or other sharing/download/VPN servers. The only toolbox patch
  guards Docker configuration/autostart when dockerd is absent; it does not
  redesign or restrict the native updater. OpenClash and Tailscale are initially
  installed but disabled until configured.
- No automatic persistent boot-environment mutation: omit `aml_autoscript` and
  recovery `u-boot.usb/sd`. The N1 must already have an appropriate USB boot setup;
  any required boot-environment changes need separate review and authorization.

## Initial management policy

The sole workflow requires one ed25519 **public** SSH key. No secret, password,
subscription, VPN auth key or personal private key belongs in this repository.
The image starts as a DHCP client on eth0, not a DHCP server, avoiding an assumed
static address or rogue DHCP service on the existing network. SSH permits keys
only; the root password is locked. After finding its DHCP lease, set a password
over key-authenticated SSH before logging into LuCI. This is a conservative
first-boot policy, not a preconfigured transparent proxy deployment.

The exact management network, OpenClash rules, DNS/TPROXY routing and Tailscale
route interaction still need configuration and real N1 acceptance testing.
Timezone: Asia/Shanghai (UTC+8). NTP remains enabled; proxy/VPN services do not autostart.

## Factory DNS policy and reboot limitation

The finalizer writes a clean `/etc/config/dhcp` and the pinned dnsmasq service's
`S19dnsmasq` link. Both LAN and WAN have `ignore=1`, `dhcpv4=disabled`,
`dhcpv6=disabled` and `ra=disabled`. The named `odhcpd` section has `maindhcp=0`;
its presence prevents the package's first-boot defaults from replacing the LAN
modes. No DHCP ranges are configured, and odhcpd is not enabled at boot.

dnsmasq uses `interface=loopback`, explicit `listen_address` values `127.0.0.1`
and `::1`, and `nonwildcard=1` (bind-dynamic). DNS TCP/UDP port 53 is intended
only on those loopback addresses, not eth0, tailscale0 or wildcard sockets.
`localuse=1` delegates system resolver setup/restoration to the native dnsmasq
init script; `cachelocal=1` prevents prepending LAN DNS to the loopback system
resolver, and `cachesize=0` disables the forwarding cache. Do not hand-edit or
replace `/etc/resolv.conf` as part of image preparation.

Factory upstreams remain dynamic: `noresolv=0`,
`resolvfile=/tmp/resolv.conf.d/resolv.conf.auto`, and no fixed `server` list.
The image does **not** bake in `127.0.0.1#7874` or `noresolv=1`. A later,
separately configured OpenClash uses its native DNS takeover/restoration; neither
its init script nor its startup policy is changed here. OpenClash and Tailscale
remain disabled at boot, and no personal subscription, VPN state or key is copied.

**Reboot risk after runtime takeover:** OpenClash can persist its 7874 upstream
and `noresolv=1` during use. If native restoration has not completed before a
reboot, dnsmasq can restart pointing at an absent core, because OpenClash does
not autostart. This change deliberately includes **no rc.local cleanup or
automatic recovery**; native rc.local handles first-boot/partition setup, not
OpenClash DNS cleanup. Restore direct DNS
with the native mechanism before rebooting, or separately review a recovery
policy. The clean factory baseline does not guarantee recovery from residual
runtime configuration.

This source change includes no Tailscale exit-node/private-destination firewall
rules. DNS defaults alone do not establish household isolation or exit routing.
Local regression tests check the generated policy, service link and repeat
application while retaining earlier NTP/module/OpenClash tests. They do not boot
the new image or prove live socket binding. Fresh-image DHCP/RA silence,
loopback-only TCP/UDP53, native resolver start/stop, later OpenClash takeover and
residual-takeover reboot behavior still require real N1 acceptance testing.
No production N1 changes, reboot, flashing or Actions build are part of this
source-only update.

## Inputs, reuse and reproducibility

`inputs.lock.json` fixes ImageBuilder/SDK/release/source assets and the historical kernel
baseline; production uses the fixed-version current-official policy above.
`boot-inputs.lock.json`
fixes each actually used Armbian/U-Boot file by commit and content hash; no moving
firmware or luci-app-amlogic repositories are fetched. `official-apks.lock.json`
is a historical package audit baseline, not a production input whitelist or the final installed list;
`official-indexes.lock.json` records baseline signed metadata and approved feed locations.
`modules.lock.json` records reviewed module paths/dependencies and baseline hashes;
actual production module hashes come from the per-build manifest.
Missing pinned assets or current required packages and integrity failures stop the build; no fallback.
The five reviewed signed indexes are vendored under `indexes/` (about 1.4 MB).
A versioned release directory is not a frozen package snapshot: the authorized
2026-12-01 refresh updates package locks and corresponding signed indexes together.
All APKs use exact official URLs; the superseded `payloads/` snapshots are
removed. Current selection is explicitly accepted by manual workflow, not an
unsigned replacement or fallback. Current indexes/APKs use fresh isolated work
files, not historical version-named cache entries. `--verify-only` checks source/boot inputs
and the release manifest plus current kernel compatibility, not the official APK
dependency closure.

Existing validated SDK/ImageBuilder downloads can be supplied with `--cache`.
Verification-only usage: `python3 config/n1-stable/build.py --verify-only
--cache /path/to/seeded-cache --work /path/to/new-isolated-work`.
Current official identity requires online API checks even with a seeded cache;
`build.py --offline` fails closed instead of presenting an old asset as current.
Use `--verify-only` locally: full image-file/loop packaging is restricted to the
approved GitHub-hosted runner. Reuse downloaded inputs, not mutated SDK outputs.

The workflow pins checkout/upload actions to commits and records the checkout,
runner OS/packages, locks, pre-swap package manifest, final module manifest and
artifact checksums. Host apt packages follow Ubuntu's signed repository and are
recorded, not version-locked: this is input-traceable, **not bit-for-bit reproducible**.
The kernel has per-build GitHub API digests; separate bootloader assets remain
hash-pinned, without independently authenticated author signatures.
An ephemeral local build key attests reviewed packaging only;
its private half is never included in firmware or uploaded artifacts.

## Userspace check and approved refresh

`userspace.py` is the shared Linux/WSL acquisition/verification tool used by
`build.py`. Add `--current` to the command below to exercise current build-input
selection: no old APK cache or version/metadata approval flags are needed. It
records baseline version/hash/closure differences and the current metadata, without
claiming a complete old/new script comparison. It rereads indexes to reject races.
Its default comparison mode prepares a separately approved repository baseline
refresh, not a mandatory pre-build gate. Neither mode modifies repository locks/indexes.
Use it for application additions, userspace updates and package mismatches, not
mechanically for configuration/documentation edits or as part of a kernel update.
The repository skill at `.agents/skills/checking-n1-userspace/SKILL.md` describes
task selection and approval boundaries; root `AGENTS.md` provides its explicit path.
Start Amp with this repository as its workspace for local skill discovery. A session
started from a parent directory does not necessarily register skills inside nested
repositories: this session's parent workspace did not list this skill after reload.
In that case explicitly read `<repository>/AGENTS.md` and the skill at the path
above, and run commands with the repository root as the working directory. Merely
changing a shell command's directory does not change the session's skill registry.
Automatic discovery from a repository-root session and task-trigger behavior have
not been evaluated; no model-evaluation threads were created.

Prerequisites are Python 3.11+, curl, tar, host depmod, and an existing extracted
hash-locked ImageBuilder with its host apk/zstd. Supply an existing input cache
containing the pinned ImageBuilder archive, and a signed local repository with
exactly its three bundled inputs plus the built OpenClash, toolbox and Chinese APKs and their
**public** signing key. No private key is needed. The ImageBuilder archive hash
authenticates the host apk and official public key before use. Missing artifacts
are a prerequisite to resolve, not permission to build a new image or request secrets.

Supply an audited pre-kernel-swap `etc/apk/world` from the existing build tree.
The tool preserves its base constraints and applies additions/exclusions from
`packages.txt`; review this world when adding or removing an application. Do not
substitute a post-swap kernel registration for a verified official base world.

From the repository root, using paths to those existing inputs:

```sh
python3 -B config/n1-stable/userspace.py \
  --imagebuilder /path/to/pinned-imagebuilder \
  --cache /path/to/verified-input-cache \
  --local-repo /path/to/existing-signed-local-repo \
  --local-public-key /path/to/local-public-key.pem \
  --world /path/to/audited/etc/apk/world \
  --work .amp/in/userspace-review
```

The work directory must be new and under repository `.amp/in/`; the tool chooses
a fresh directory there when `--work` is omitted. Keep `/.amp/in/` in the local
Git exclude file. It holds temporary downloads, a candidate profile, public keys,
old/new metadata and `review.md`/`review.json`, not a permanent snapshot store.
Current selection and default comparison contact official URLs. `--feed-dir /path/to/replay` instead reads
`indexes/0..4/packages.adb` there and exact content-addressed APKs from `--cache`;
this explicitly labelled offline replay is not a current-upstream availability check.

Checks verify old locked index hashes/signatures, current index signatures,
APK metadata against signed entries, every regular-file payload hash/length,
and dependency solving with apk's real solver and local-first repository order.
The report classifies unchanged, same-version content changes, version changes,
added/removed closure members, missing packages and verification failures. It
includes old/new dependencies, provides, install-if, scripts and triggers. An
unavailable hash-matching old APK blocks default-mode script comparison and baseline refresh, not current builds; it never
silently downloads a replacement as if it were the old package. Changed kmods
require a separate kernel review rather than being accepted in userspace refresh.
Dependency/index failures produce `failure.json` and a nonzero exit; per-package
failures appear as blockers in the review. A successful check is not approval:
review changed payload/source behavior and metadata before accepting a baseline refresh.

Only for repository baseline maintenance, after the user explicitly approves the default comparison candidate and any version/metadata
changes, use the printed SHA-256 of the exact `review.json`:

```sh
python3 -B config/n1-stable/userspace.py \
  --refresh .amp/in/userspace-review --approve-report APPROVED_REVIEW_SHA256
```

Add `--accept-version-changes` only when the user accepted the listed upgrades;
add `--accept-metadata-changes` only when they accepted dependency/closure or
script/trigger changes. These flags record a human decision, not proof of one.
The source fingerprint and every reviewed candidate file must still match.
No redownload, implicit approval, signature bypass or fallback occurs on refresh.
`--current` reports cannot authorize this baseline operation.

Before replacing the two locks and corresponding original signed indexes,
refresh performs strict offline installation without target scripts, checks
installed versions/closure, invokes the existing full finalizer and runs all
`test_*.py` regressions. Its cache must also contain the exact pinned kernel,
`bootfs/uEnv.txt` and compressed mihomo inputs. This userspace-only validation
uses a labelled offline-baseline kernel manifest with the independent checks
above; it does not acquire or approve a current production kernel.
It uses real package/kernel/boot
payloads with a synthetic public SSH key and representative boot/service links;
it does not invoke ImageBuilder packaging, mounts or target code. Failed validation
leaves source locks unchanged; replacement errors restore the previous bytes.
Multi-file replacement is not crash-atomic across power loss/process termination;
inspect Git state before resuming an interrupted refresh. Disposable validation
trees are removed; keep review evidence until reviewed, then delete unused work.

This is not ARM execution, target install-script, full image, boot or traffic
acceptance. Current builds no longer enforce historical APK SHA/version gates;
signature, solver, frozen-input and independent N1 checks still fail closed.
Neither mode commits/pushes, starts workflows or accesses N1. Run local regressions
with `python3 -B -m unittest discover -s config/n1-stable -p 'test_*.py' -v`.
Set `N1_TEST_APK=/path/to/pinned-imagebuilder/staging_dir/host/bin/apk` to include
the real-host solver and signed current-input integration regressions; without it they are explicitly skipped.
The solver first requires `add --simulate` to accept the entire world, because
`query --recursive` alone can silently omit unknown constraints and exit zero.

## GitHub approval gates

The user created the public fork `jasond1016/amlogic-s9xxx-openwrt`, approved
whole-image updates and merged the preparation into `main`. Earlier commit/push
approvals covered their delivered changes, not future edits. Obtain current
authorization before committing/pushing new work.
The user alone will trigger the next manual build; do not dispatch or re-run it.
Use SSH Git remotes: `git@github.com:jasond1016/amlogic-s9xxx-openwrt.git`
for origin and `git@github.com:ophub/amlogic-s9xxx-openwrt.git` for upstream.
Local SSH authentication identifies `jasond1016`; HTTPS credentials are not used.
Git SSH access does not establish Amp App or Actions API permissions.

The fork's default branch remains `main` and includes this workflow and the
disabled inherited workflows. After a fix, use **Run workflow**, select `main`,
and verify the new checkout SHA; **Re-run jobs** on the old failed run would still
build the old SHA. Coordinate one trigger only. Provide only the approved N1
ed25519 public key, never its private key or passphrase.

Only `.github/workflows/n1-stable.yml` is active; seven inherited workflows are
kept as `.yml.disabled` on this branch for upstream comparison. No push/PR/cron/repository_dispatch
triggers, deployment, release publishing, or physical-disk destinations exist.
The manual job uses standard `ubuntu-24.04` x64, has a 90-minute timeout and keeps
artifacts for three days. Standard hosted compute for a public repository is free
under GitHub's current terms; artifact storage is a separate allowance/cost.
Private repositories use included compute minutes then paid usage; larger runners
can be billed even for public repositories. The user accepted this billing model;
authorization is not permission to schedule builds or run repeated build attempts.

Before any flashing, separately approve the image and verify the SHA-256. The
USB's previous full-capacity PASS remains valid; random test data is expected and
does not call for another disk test or recovery. No media/N1 operations are part
of this preparation.

## Historical slim-profile change list and validation boundary

| Path | Change |
| --- | --- |
| `remake` | Three-line optional N1 policy hook; no wholesale upstream rewrite |
| `.github/workflows/n1-stable.yml` | Manual-only, pinned actions, read-only token, bounded standard runner |
| Seven existing `.yml` files | Renamed `.yml.disabled`, contents unchanged |
| `packages.txt` | Explicit retained services and exclusions |
| Five `*.lock.json` files and `indexes/` | Release/source/boot/APK/index/module locks and signed metadata snapshots |
| `openwrt-build-gpg.asc` | Pinned public release-signing key, no private material |
| `build.py` | Reuse/verify downloads, scoped SDK build, authenticated local mirrors, ImageBuilder and CI-only packaging |
| `openclash-offline-init.patch`, `test_build.py` | Prevent host runtime-helper loading and regress ambiguous rootfs selection |
| `pack.sh`, `finalize.py` | Replace moving downloads and unsafe defaults; sanitize before snapshot and record actual payloads |

Local validation passed source archive hashes and official GPG manifest, all five
index signatures, Python/Bash/YAML checks, original-workflow content comparisons,
and strict offline installation of the actual selected dependency closure:
**167 packages**, including Tailscale 1.104.1-r1 and OpenClash 0.48.002. The
actual-file finalizer retained **35 verified modules**, preserved SSH/NTP startup
fixtures, disabled OpenClash/Tailscale, locked root password, removed APK, and
rejected missing/malformed/multiline SSH keys. Assembly used `--no-scripts`;
the finalizer test used representative service links, not a booted target.

The first Actions run, `46029206466` at `5045820`, reached ImageBuilder completion
but failed on ambiguous rootfs discovery. Its runtime-helper warnings were
reproduced with the real `rc.common` and pinned OpenClash scripts: offline
disable sources the init script on the host, not inside the target root. They
were not a missing target package or a service-start command.

The fix was validated locally by rebuilding and verifying the patched SDK APK,
then running real `make image` with no external networking. Both actual tarballs
were produced; the generic/targz manifest entry and hash selected the correct one.
The target-helper errors disappeared, SSH/NTP links remained, and OpenClash and
Tailscale stayed disabled. Regression tests reject missing/duplicate candidates,
wrong target/version and changed payloads. Run them with
`python3 config/n1-stable/test_build.py -v`.

The later sysntpd/boot-link regression tests also check idempotent resolver
dependency insertion, unchanged jail policy and permissions, refusal of unexpected
init layouts, exact-only link removal and rejection of a non-builtin feature.
On the running N1, isolated disposable procd/ujail services reproduced the stale
empty resolver without file tracking, then verified empty-to-populated and later
changed-content replacements with tracking. An identical-content replacement did
not restart the service. These tests used private events/files, not real interface
events or production DNS changes. The running system received the same one-line
sysntpd patch and four guarded link removals, activated by one service reload.
All 35 module payload hashes and network/time/SSH settings remained unchanged.
The next image records the patched sysntpd SHA-256 in `final-image.json`.
This is not a real reboot/DHCP-renewal test or a newly built image acceptance test.

OpenClash default-policy regressions additionally cover absent/old interface
values, keeping the proxy disabled, preserving other options and sections,
idempotence, and refusal of an unexpected template layout. The finalizer uses
`eth0`, not the logical interface name `lan`, when selecting the IPv4 source.

This local check reused isolated SDK/ImageBuilder copies, not a fresh CI runner.
It did **not** create N1 loop images/partitions, boot N1 or verify traffic. Full
ophub packaging and the new GitHub run remain separate verification gates. No
flashing was performed; a userspace tarball is not a tested bootable N1 image.
