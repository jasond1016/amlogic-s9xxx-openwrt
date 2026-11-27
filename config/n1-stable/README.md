# N1 stable slim image

Preparation branch based on ophub/amlogic-s9xxx-openwrt commit
`30551662cadb27d89c92e4f470337fff5d7d30ab`. This is not official OpenWrt
N1 hardware support. The userspace is supported OpenWrt 25.12.6; the N1 kernel
is the separately pinned ophub 6.12.119. No new image has been boot-tested.

## Scope and changes

- Keep LuCI, SSH, BusyBox NTP, OpenClash 0.48.002 and its APK dependencies,
  mihomo v1.19.34, Tailscale, firewall4/nftables and required kernel modules.
- Resolve normal APK dependencies with signatures enabled, then use ophub's
  image-file partitioning/boot assembly. A three-line upstream hook selects
  the N1 policy; it replaces moving dependency downloads and rootfs defaults.
- Official packages are fetched by exact URL and SHA-256. Their original signed
  indexes are also pinned and verified; APK installation authenticates package
  contents against those indexes, including payloads without individual signatures.
  The SDK builds OpenClash from pinned source, signing
  directly in `apk mkpkg`; `NO_DEPS=1` skips recursive *compilation*, not
  dependency checking. No runtime installation uses `allow-untrusted`.
- The official ImageBuilder's three bundled unsigned packages are authenticated
  by its archive's signed release manifest. Its normal index-generation-only
  `mkndx --allow-untrusted` exception is retained; the generated index is signed
  and verified. Global `CONFIG_SIGNATURE_CHECK=y` is required.
- No custom kernel capability repository. After the kernel swap, remove APK,
  LuCI package management and generic sysupgrade, rather than leave misleading
  official kernel registration. Preserve the original **pre-kernel-swap** package
  database as a build record, and separately record final kernel/module hashes.
  Updates require a reviewed whole-image rebuild; never install official kmods.
- Only the N1 DTB and the audited 35-module closure are retained. Wired Ethernet,
  storage, Btrfs and the N1 watchdog are built into this pinned kernel. This
  removes loadable Wi-Fi/GPU/NFS/CIFS and other-board drivers, not features
  compiled into the prebuilt kernel. Removing kernel builtins requires a kernel
  rebuild and is outside this ImageBuilder route.
- Do not inject Docker, NFS/Samba, ttyd, luci-app-amlogic, automatic P3/P4 resize,
  eMMC installation/update/backup tools, or upstream custom startup scripts.
  OpenClash and Tailscale stay installed but disabled until configured.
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
Timezone: Asia/Tokyo. NTP remains enabled; proxy/VPN services do not autostart.

## Inputs, reuse and reproducibility

`inputs.lock.json` fixes release, kernel and source assets. `boot-inputs.lock.json`
fixes each actually used Armbian/U-Boot file by commit and content hash; no moving
firmware or luci-app-amlogic repositories are fetched. `official-apks.lock.json`
is a bounded set of package inputs, not the final installed list;
`official-indexes.lock.json` pins the original signed metadata used to install them.
`modules.lock.json` records actual ophub module paths, hashes and dependencies.
Missing/deleted assets or hash mismatches stop the build; no latest-version fallback.
The five original signed indexes are vendored under `indexes/` (about 1.4 MB).
This matters: the live 25.12.6 LuCI index already advanced during preparation;
a versioned release directory is not a frozen package snapshot. The locked
`luci-base` URL now returns 404. Only the old LuCI payloads are therefore vendored
under `payloads/`, verified against the same original signed index and SHA-256
locks; the other APKs still use their exact locked URLs. No silent version update
or unsigned replacement is permitted.

Existing validated SDK/ImageBuilder downloads can be supplied with `--cache`.
Verification-only usage: `python3 config/n1-stable/build.py --verify-only
--offline --cache /path/to/seeded-cache --work /path/to/isolated-work`.
Use `--verify-only` locally: full image-file/loop packaging is restricted to the
approved GitHub-hosted runner. Reuse downloaded inputs, not mutated SDK outputs.

The workflow pins checkout/upload actions to commits and records the checkout,
runner OS/packages, locks, pre-swap package manifest, final module manifest and
artifact checksums. Host apt packages follow Ubuntu's signed repository and are
recorded, not version-locked: this is input-traceable, **not bit-for-bit reproducible**.
The ophub kernel/boot assets have pinned hashes, not independently authenticated
author signatures. An ephemeral local build key attests reviewed packaging only;
its private half is never included in firmware or uploaded artifacts.

## GitHub approval gates

The user created the public fork `jasond1016/amlogic-s9xxx-openwrt` and approved
whole-image updates and committing/pushing this preparation on `n1-stable`.
Use SSH Git remotes: `git@github.com:jasond1016/amlogic-s9xxx-openwrt.git`
for origin and `git@github.com:ophub/amlogic-s9xxx-openwrt.git` for upstream.
Local SSH authentication identifies `jasond1016`; HTTPS credentials are not used.
Git SSH access does not establish Amp App or Actions API permissions.

The fork's default branch is still `main`. GitHub requires a workflow to exist
on the default branch for `workflow_dispatch` discovery. A branch-only push does
not make this first workflow ready to run: obtain approval either to merge this
reviewed branch into `main` (including disabling inherited workflows), or to change
the default branch to `n1-stable`. Neither action nor a workflow run is authorized
by approval to push this branch. Do not merge, change defaults or dispatch to test it.

Only `.github/workflows/n1-stable.yml` is active; seven inherited workflows are
kept as `.yml.disabled` on this branch for upstream comparison. No push/PR/cron/repository_dispatch
triggers, deployment, release publishing, or physical-disk destinations exist.
The manual job uses standard `ubuntu-24.04` x64, has a 90-minute timeout and keeps
artifacts for three days. Standard hosted compute for a public repository is free
under GitHub's current terms; artifact storage is a separate allowance/cost.
Private repositories use included compute minutes then paid usage; larger runners
can be billed even for public repositories. Confirm visibility, account limits
and the first run before invoking Actions. No Actions run has been authorized here.

Before any flashing, separately approve the image and verify the SHA-256. The
USB's previous full-capacity PASS remains valid; random test data is expected and
does not call for another disk test or recovery. No media/N1 operations are part
of this preparation.

## Actual change list and validation boundary

| Path | Change |
| --- | --- |
| `remake` | Three-line optional N1 policy hook; no wholesale upstream rewrite |
| `.github/workflows/n1-stable.yml` | Manual-only, pinned actions, read-only token, bounded standard runner |
| Seven existing `.yml` files | Renamed `.yml.disabled`, contents unchanged |
| `packages.txt` | Explicit retained services and exclusions |
| Five `*.lock.json` files and `indexes/` | Release/source/boot/APK/index/module locks and signed metadata snapshots |
| `openwrt-build-gpg.asc` | Pinned public release-signing key, no private material |
| `build.py` | Reuse/verify downloads, scoped SDK build, authenticated local mirrors, ImageBuilder and CI-only packaging |
| `pack.sh`, `finalize.py` | Replace moving downloads and unsafe defaults; sanitize before snapshot and record actual payloads |

Local validation passed source archive hashes and official GPG manifest, all five
index signatures, Python/Bash/YAML checks, original-workflow content comparisons,
and strict offline installation of the actual selected dependency closure:
**167 packages**, including Tailscale 1.104.1-r1 and OpenClash 0.48.002. The
actual-file finalizer retained **35 verified modules**, preserved SSH/NTP startup
fixtures, disabled OpenClash/Tailscale, locked root password, removed APK, and
rejected missing/malformed/multiline SSH keys. Assembly used `--no-scripts`;
the finalizer test used representative service links, not a booted target.

These checks did **not** execute the new workflow or a fresh end-to-end SDK/`make
image` build, create loop devices/partitions, run target initialization scripts,
boot N1 or verify traffic. Earlier scoped SDK/signing success was reused; do not
call this a tested bootable image until the approved CI build and later physical
acceptance pass. No Actions run or flashing was performed.
