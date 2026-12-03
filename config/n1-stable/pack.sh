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
    [[ "${DISTRIB_ID:-}" == OpenWrt && "${DISTRIB_RELEASE:-}" == 25.12.6 ]] ||
        error_msg 'N1 rootfs must be official OpenWrt 25.12.6'
    # Official rootfs lacks ophub's custom DISTRIB_SOURCE* extensions.
    source_repo='github.com/openwrt/openwrt'
    source_codename='openwrt'
    source_branch='openwrt-25.12'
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
