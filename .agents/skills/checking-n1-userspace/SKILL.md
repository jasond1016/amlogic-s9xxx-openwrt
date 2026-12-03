---
name: checking-n1-userspace
description: "Checks N1 current official APK selection, signed indexes and dependencies for package additions, updates or hash mismatches. Distinguishes manual-workflow build authorization from repository baseline refresh. Not for configuration-only edits or kernel upgrades."
---

# Checking N1 Userspace

The user's manual **Run workflow** authorizes that build's current official package versions and dependency/script changes within the existing OpenWrt release, target architecture and approved feeds. Do not request separate package-version/metadata approval for that build or restore historical APK SHA gates. A versioned feed can replace same-version bytes: authenticate one current closure instead of changing only a failed SHA.

`build.py` reuses `userspace.py` current selection, checks signed indexes and all selected payloads, rereads indexes to reject acquisition races, then installs from the frozen local inputs without external networking. Required packages, solver conflicts, signatures/integrity and independent N1 finalizer checks still fail closed. SDK/ImageBuilder, third-party sources, OpenClash/mihomo and boot inputs remain pinned; the separate fixed-version current 6.12.120 kernel policy is unchanged. Manual workflow authorization does not authorize an agent to dispatch/re-run it, commit/push or access N1.

## Decide whether checking is relevant

- Check when changing `packages.txt`, official APK/index baselines, or investigating a package fetch/signature/dependency failure. Use `--current` to exercise build input selection without editing baselines; default comparison mode is for a proposed repository baseline refresh.
- For configuration-only, documentation-only or unrelated upstream changes, use the relevant local tests without mechanically downloading feeds. Reading this skill does not require running its tool.
- Handle kernel/module/boot input updates separately. Current official kmods may follow the solver but are replaced by the independently checked ophub closure; do not weaken those checks. Default baseline-comparison mode still flags changed kmods for separate review.

## Check and review

Read the **Userspace check and approved refresh** section in `config/n1-stable/README.md` for prerequisites and complete commands. Run them with the repository root as the command working directory, using the existing pinned ImageBuilder, input cache, signed local repository, its public key and the audited pre-kernel-swap APK world. Run on Linux/WSL, not on N1. Do not build missing inputs or acquire credentials without the corresponding authorization.

Both modes download into ignored `.amp/in/` work files, verify signatures/payloads, solve the closure, record actual versions/sources/hashes and baseline differences, and leave repository locks/indexes unchanged. `--current` does not require old APK caches or human acceptance flags; default comparison mode needs old payloads to compare scripts before a baseline refresh. `--feed-dir` is labelled offline replay, not evidence of current upstream availability.

Summarize unchanged packages, same-version replacements, upgrades, closure changes and invalid inputs. For a repository baseline refresh, inspect old/new metadata and changed payload/source behavior before recommending acceptance. For current builds, the manual workflow already accepts official version and metadata changes, not arbitrary sources or compatibility failures. A signature is not target-runtime proof; report that limitation and retain strict integrity and compatibility checks.

## Repository baseline refresh is a separate decision

Builds emit per-build locks/provenance without rewriting committed baselines. Only when asked to update those baselines, obtain approval for the default comparison report and its version/dependency/script changes, then run `--refresh WORK --approve-report REVIEW_SHA256` with the corresponding `--accept-version-changes` / `--accept-metadata-changes` flags. A `--current` report cannot be used for this operation. Do not confuse this optional maintenance gate with permission for each manual build.

Refresh rechecks the reviewed files, performs strict offline installation without target scripts, invokes the existing full finalizer with pinned kernel/boot inputs, and runs repository regressions before replacing the APK/index locks together. Missing validation inputs or failed checks stop the refresh. Do not remove a blocker or weaken validation to make it proceed.

Report what changed, validation results and unverified target behavior. Keep the review files until the user has reviewed the result, then remove disposable downloads when no longer needed. Do not put APKs or credentials in Git. Refresh does not authorize commit/push, workflow dispatch, full-image packaging or N1 access; those remain separate user decisions. Do not create snapshot storage, monitors or prompt-evaluation threads.
