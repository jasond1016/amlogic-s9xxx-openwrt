---
name: checking-n1-userspace
description: "Checks N1 userspace APK locks, signed indexes and dependency changes when adding applications, updating packages or diagnosing package hash mismatches. Separates review from explicitly authorized refresh. Not for configuration-only edits or kernel upgrades."
---

# Checking N1 Userspace

Run the check tool for N1 application additions, userspace dependency updates, and APK/index hash mismatches. A versioned OpenWrt feed can replace same-version APK bytes; changing only the failed SHA does not preserve the authenticated dependency closure.

## Decide whether checking is relevant

- Check when changing `packages.txt`, official APK/index locks, userspace package versions, or investigating a package fetch/signature/dependency failure. Use the results to propose changes, not to apply them automatically.
- For configuration-only, documentation-only or unrelated upstream changes, use the relevant local tests without mechanically downloading feeds. Reading this skill does not require running its tool.
- Handle kernel/module/boot input updates separately. Do not turn a kernel update into a userspace refresh. If the userspace check flags changed kmods, report the separate review requirement.

## Check and review

Read the **Userspace check and approved refresh** section in `config/n1-stable/README.md` for prerequisites and complete commands. Run them with the repository root as the command working directory, using the existing pinned ImageBuilder, input cache, signed local repository, its public key and the audited pre-kernel-swap APK world. Run on Linux/WSL, not on N1. Do not build missing inputs or acquire credentials without the corresponding authorization.

The default mode downloads current official indexes and selected packages into ignored `.amp/in/` work files, verifies signatures and payloads, solves the closure, and writes `review.md` and `review.json`. It leaves repository locks/indexes unchanged. `--feed-dir` is explicitly labelled offline replay, not evidence of current upstream availability. Missing old payloads mean script comparison is incomplete and block refresh; supply an existing hash-matching cache rather than guessing.

Summarize unchanged packages, same-version content changes, version changes, missing/invalid inputs, closure changes, and dependency/script changes. Inspect the old/new metadata in the work directory and review actual changed payload/source behavior before recommending acceptance. A valid signature does not establish compatibility or justify accepting a version change. Preserve the existing strict build errors; never fix a mismatch with an unsigned install or silent fallback.

## Refresh only after a separate user decision

Ask whether to refresh the reviewed candidate and whether to accept its version and dependency/script changes. Only after explicit approval, run `--refresh WORK --approve-report REVIEW_SHA256`, adding `--accept-version-changes` and/or `--accept-metadata-changes` only for changes the user accepted. These flags attest to an existing user decision; the tool cannot grant permission. Approval covers the exact review bytes, not a later download or changed source tree.

Refresh rechecks the reviewed files, performs strict offline installation without target scripts, invokes the existing full finalizer with pinned kernel/boot inputs, and runs repository regressions before replacing the APK/index locks together. Missing validation inputs or failed checks stop the refresh. Do not remove a blocker or weaken validation to make it proceed.

Report what changed, validation results and unverified target behavior. Keep the review files until the user has reviewed the result, then remove disposable downloads when no longer needed. Do not put APKs or credentials in Git. Refresh does not authorize commit/push, workflow dispatch, full-image packaging or N1 access; those remain separate user decisions. Do not create snapshot storage, monitors or prompt-evaluation threads.
