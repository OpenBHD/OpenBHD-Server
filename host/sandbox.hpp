#pragma once
// Apply before starting threads. No privileges or external policy files required.
#if defined(__linux__)
#include <cerrno>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stdexcept>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
#if __has_include(<linux/landlock.h>)
#include <linux/landlock.h>
#endif
namespace obhd {
enum class Role { Host, Client, Launcher };
struct Protection {
    int landlock;
    bool filter;
};
namespace sandbox {
inline int restrictFiles(Role role) {
#if defined(SYS_landlock_create_ruleset) && defined(LANDLOCK_CREATE_RULESET_VERSION)
    int abi = int(syscall(SYS_landlock_create_ruleset, nullptr, 0, LANDLOCK_CREATE_RULESET_VERSION));
    if (abi < 1)
        return 0;
    landlock_ruleset_attr rules{};
    // Desktop tools and Wine must write to game folders chosen after startup.
    // Forbid creation of special devices. The host never needs filesystem writes.
    rules.handled_access_fs = LANDLOCK_ACCESS_FS_MAKE_CHAR | LANDLOCK_ACCESS_FS_MAKE_BLOCK;
    if (role == Role::Host) {
        rules.handled_access_fs |=
            LANDLOCK_ACCESS_FS_EXECUTE | LANDLOCK_ACCESS_FS_WRITE_FILE | LANDLOCK_ACCESS_FS_REMOVE_DIR |
            LANDLOCK_ACCESS_FS_REMOVE_FILE | LANDLOCK_ACCESS_FS_MAKE_DIR | LANDLOCK_ACCESS_FS_MAKE_REG |
            LANDLOCK_ACCESS_FS_MAKE_FIFO | LANDLOCK_ACCESS_FS_MAKE_SYM | LANDLOCK_ACCESS_FS_MAKE_SOCK;
        // TRUNCATE is bit 14 in ABI 3, including when built against older headers.
        if (abi >= 3)
            rules.handled_access_fs |= 1ULL << 14;
    }
    // Landlock denies cross-directory renames by default. Preserve desktop
    // file moves on ABI 2+, skip the desktop layer on ABI 1.
    if (role != Role::Host) {
        if (abi < 2)
            return 0;
        rules.handled_access_fs |= 1ULL << 13;
    }
    int fd = int(syscall(SYS_landlock_create_ruleset, &rules, sizeof(rules), 0));
    if (fd < 0)
        return 0;
    bool ok = true;
    if (role != Role::Host) {
        landlock_path_beneath_attr path{};
        path.allowed_access = 1ULL << 13;
        path.parent_fd = open("/", O_PATH | O_CLOEXEC | O_DIRECTORY);
        ok = path.parent_fd >= 0 &&
             !syscall(SYS_landlock_add_rule, fd, LANDLOCK_RULE_PATH_BENEATH, &path, 0);
        if (path.parent_fd >= 0)
            close(path.parent_fd);
    }
    if (ok)
        ok = !syscall(SYS_landlock_restrict_self, fd, 0);
    close(fd);
    return ok ? abi : 0;
#else
    (void)role;
    return 0;
#endif
}
inline bool restrictCalls(Role role) {
#if defined(__x86_64__) || defined(__aarch64__)
#if defined(__x86_64__)
    constexpr unsigned arch = AUDIT_ARCH_X86_64;
#else
    constexpr unsigned arch = AUDIT_ARCH_AARCH64;
#endif
    constexpr unsigned denied = SECCOMP_RET_ERRNO | EPERM;
    // A launcher can also spawn 32-bit Wine. Native game and host processes
    // accept only their own architecture and never run another executable.
    const unsigned other = role == Role::Launcher ? SECCOMP_RET_ALLOW : denied;
#define OBHD_BLOCK(n)                                                                                  \
    BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_##n, 0, 1), BPF_STMT(BPF_RET | BPF_K, denied)
    sock_filter code[] = {BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(seccomp_data, arch)),
                          BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, arch, 1, 0),
                          BPF_STMT(BPF_RET | BPF_K, other),
                          BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(seccomp_data, nr)),
#ifdef __X32_SYSCALL_BIT
                          BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, __X32_SYSCALL_BIT, 0, 1),
                          BPF_STMT(BPF_RET | BPF_K, denied),
#endif
                          OBHD_BLOCK(bpf),
                          OBHD_BLOCK(kexec_load),
                          OBHD_BLOCK(reboot),
                          OBHD_BLOCK(pivot_root),
                          OBHD_BLOCK(init_module),
                          OBHD_BLOCK(finit_module),
                          OBHD_BLOCK(delete_module),
                          OBHD_BLOCK(open_by_handle_at),
                          OBHD_BLOCK(swapon),
                          OBHD_BLOCK(swapoff),
                          OBHD_BLOCK(mount),
                          OBHD_BLOCK(umount2),
                          OBHD_BLOCK(sethostname),
                          OBHD_BLOCK(setdomainname),
#ifdef __NR_kexec_file_load
                          OBHD_BLOCK(kexec_file_load),
#endif
#ifdef __NR_fsopen
                          OBHD_BLOCK(fsopen),
                          OBHD_BLOCK(fsmount),
                          OBHD_BLOCK(move_mount),
                          OBHD_BLOCK(open_tree),
#endif
                          BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)};
    sock_filter locked[] = {OBHD_BLOCK(ptrace),
                            OBHD_BLOCK(process_vm_writev),
                            OBHD_BLOCK(process_vm_readv),
                            OBHD_BLOCK(execve),
                            OBHD_BLOCK(execveat),
                            OBHD_BLOCK(unshare),
                            OBHD_BLOCK(setns),
                            OBHD_BLOCK(perf_event_open),
                            OBHD_BLOCK(userfaultfd),
                            OBHD_BLOCK(keyctl),
                            BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)};
#undef OBHD_BLOCK
    auto apply = [](sock_filter *ops, size_t count) {
        sock_fprog program{static_cast<unsigned short>(count), ops};
        return prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program) == 0;
    };
    if (!apply(code, sizeof(code) / sizeof(*code)))
        return false;
    if (role == Role::Launcher)
        return true;
    // The first filter has already rejected non-native architectures.
    sock_filter withNumber[1 + sizeof(locked) / sizeof(*locked)] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(seccomp_data, nr))};
    std::memcpy(withNumber + 1, locked, sizeof(locked));
    return apply(withNumber, sizeof(withNumber) / sizeof(*withNumber));
#else
    (void)role;
    return false;
#endif
}
} // namespace sandbox
inline Protection harden(Role role = Role::Host) {
    const auto *value = std::getenv("OPENBHD_SANDBOX");
    const bool strict = value && std::strcmp(value, "required") == 0;
    Protection state{};
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0) {
        state.landlock = sandbox::restrictFiles(role);
        state.filter = sandbox::restrictCalls(role);
    }
    if (strict && (!state.landlock || !state.filter))
        throw std::runtime_error("Required Landlock or seccomp policy unavailable");
    if (value && std::strcmp(value, "report") == 0)
        std::fprintf(stderr, "Landlock ABI %d, seccomp %s\n", state.landlock,
                     state.filter ? "active" : "unavailable");
    return state;
}
} // namespace obhd
#else
namespace obhd {
inline void harden() {}
} // namespace obhd
#endif
