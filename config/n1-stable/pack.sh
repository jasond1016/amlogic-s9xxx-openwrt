#!/bin/bash
# Sourced by remake only for the explicitly selected N1 build.
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || {
    echo 'N1 packaging is CI-only; local device operations are not permitted' >&2
    exit 1
}
[[ -d "${N1_STAGE:?}" && "${PWD}" == "${GITHUB_WORKSPACE:?}" ]] || exit 1
uboot_meson_gxl=("n1.bin")

download_depends() {
    [[ "${make_openwrt[*]}" == s905d && "${auto_kernel}" == false && "${tags_list[stable]}" == 6.12.120 ]] ||
        error_msg 'N1 lock does not match requested board/kernel'
    common_files="${N1_STAGE}/common"
    platform_files="${N1_STAGE}/platform"
    different_files="${N1_STAGE}/different"
    uboot_path="${N1_STAGE}/uboot"
}

download_kernel() {
    [[ -s "${kernel_path}/stable/6.12.120/boot-6.12.120-ophub.tar.gz" ]] ||
        error_msg 'Verified pinned kernel must already be staged'
    check_kernel "${kernel_path}/stable/6.12.120"
}

refactor_rootfs() {
    python3 "${current_path}/config/n1-stable/finalize.py" \
        "${tag_rootfs}" "${tag_bootfs}" "${ROOTFS_UUID}" "${N1_STAGE}" ||
        error_msg 'N1 final image audit failed'
    # The sanitized configuration, not upstream defaults, is the reset snapshot.
    mkdir -p "${tag_rootfs}/.snapshots"
    btrfs subvolume snapshot -r "${tag_rootfs}/etc" "${tag_rootfs}/.snapshots/etc-000" ||
        error_msg 'N1 snapshot failed'
    sync
}
