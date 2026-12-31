#pragma once
// Same privacy contract in the client, launcher and server. Only the public
// project key, project number and component name differ between packages.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <random>
#include <string>
#ifndef OPENBHD_NO_REPORTS
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <shlobj.h>
#include <windows.h>
#include <winhttp.h>
#ifdef _MSC_VER
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "winhttp.lib")
#endif
#else
#include <cerrno>
#include <csignal>
#include <curl/curl.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif
#ifdef OPENBHD_NATIVE_SDK
#include <sentry.h>
#endif
#endif
namespace crash {
#ifdef OPENBHD_NO_REPORTS
inline bool pending() { return false; }
inline void start() {}
inline std::string preview() { return {}; }
inline void discard() {}
inline bool send() { return false; }
inline int review() { return 2; }
inline void prompt() {}
#else
inline constexpr char app[] = "server";
inline constexpr char host[] = "o4512698582368256.ingest.de.sentry.io";
inline constexpr char endpoint[] =
    "/api/4512698679427152/envelope/?sentry_key=3873750ba98984adae3c29fef0e8b043&sentry_version=7";
inline const char *reason(unsigned code) {
    switch (code) {
    case 1:
        return "invalid memory access";
    case 2:
        return "abort";
    case 3:
        return "illegal instruction";
    case 4:
        return "arithmetic fault";
    case 5:
        return "bus error";
    case 6:
        return "unhandled exception";
    case 7:
        return "stack overflow";
    default:
        return nullptr;
    }
}
inline bool disabled() {
    const auto value = std::getenv("OPENBHD_CRASH_REPORTS");
    return value && std::strcmp(value, "1") != 0;
}
inline unsigned previous = 0;
inline bool pending() { return previous && !disabled(); }
inline std::string preview() {
    if (!pending())
        return {};
#ifdef _WIN32
    const char *platform = "Windows";
#else
    const char *platform = "Linux";
#endif
#if defined(__aarch64__) || defined(_M_ARM64)
    const char *arch = "arm64";
#else
    const char *arch = "x64";
#endif
    return std::string("OpenBHD ") + app + "  " + platform + " " + arch + "  " + reason(previous);
}
#ifdef _WIN32
inline HANDLE marker = INVALID_HANDLE_VALUE;
inline void record(unsigned char code) {
    DWORD length = 0;
    if (marker == INVALID_HANDLE_VALUE)
        return;
    SetFilePointer(marker, 0, nullptr, FILE_BEGIN);
    WriteFile(marker, &code, 1, &length, nullptr);
}
inline LONG WINAPI onFault(EXCEPTION_POINTERS *p) {
    auto id = p->ExceptionRecord->ExceptionCode;
    record(id == EXCEPTION_ACCESS_VIOLATION      ? 1
           : id == EXCEPTION_ILLEGAL_INSTRUCTION ? 3
           : id == EXCEPTION_INT_DIVIDE_BY_ZERO  ? 4
           : id == EXCEPTION_STACK_OVERFLOW      ? 7
                                                 : 6);
    return EXCEPTION_CONTINUE_SEARCH;
}
inline void arm() {
    wchar_t local[MAX_PATH]{};
    if (FAILED(SHGetFolderPathW(nullptr, CSIDL_LOCAL_APPDATA, nullptr, SHGFP_TYPE_CURRENT, local)))
        return;
    auto file = std::filesystem::path(local) / (std::string("OpenBHD-") + app + ".fault");
    marker =
        CreateFileW(file.c_str(), GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                    nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (marker == INVALID_HANDLE_VALUE)
        return;
    BY_HANDLE_FILE_INFORMATION info{};
    if (!GetFileInformationByHandle(marker, &info) || info.nNumberOfLinks != 1 ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY))) {
        CloseHandle(marker);
        marker = INVALID_HANDLE_VALUE;
        return;
    }
    unsigned char code = 0;
    DWORD n = 0;
    if (ReadFile(marker, &code, 1, &n, nullptr) && n == 1 && reason(code))
        previous = code;
    SetUnhandledExceptionFilter(onFault);
}
inline bool post(const std::string &body) {
    struct Internet {
        HINTERNET h;
        ~Internet() {
            if (h)
                WinHttpCloseHandle(h);
        }
    };
    Internet session{WinHttpOpen(L"OpenBHD", WINHTTP_ACCESS_TYPE_NO_PROXY, nullptr, nullptr, 0)};
    if (!session.h || !WinHttpSetTimeouts(session.h, 4000, 4000, 5000, 5000))
        return false;
    std::wstring domain(host, host + sizeof(host) - 1), path(endpoint, endpoint + sizeof(endpoint) - 1);
    Internet connection{WinHttpConnect(session.h, domain.c_str(), INTERNET_DEFAULT_HTTPS_PORT, 0)};
    if (!connection.h)
        return false;
    Internet req{WinHttpOpenRequest(connection.h, L"POST", path.c_str(), nullptr, nullptr, nullptr,
                                    WINHTTP_FLAG_SECURE)};
    DWORD off = WINHTTP_DISABLE_REDIRECTS | WINHTTP_DISABLE_COOKIES | WINHTTP_DISABLE_AUTHENTICATION;
    if (!req.h || !WinHttpSetOption(req.h, WINHTTP_OPTION_DISABLE_FEATURE, &off, sizeof(off)))
        return false;
    DWORD n = DWORD(body.size()), status = 0, size = sizeof(status);
    return WinHttpSendRequest(req.h, L"Content-Type: application/x-sentry-envelope\r\n", DWORD(-1),
                              const_cast<char *>(body.data()), n, n, 0) &&
           WinHttpReceiveResponse(req.h, nullptr) &&
           WinHttpQueryHeaders(req.h, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, nullptr,
                               &status, &size, nullptr) &&
           status >= 200 && status < 300;
}
#else
inline int marker = -1;
inline void record(unsigned char code) {
    if (marker >= 0) {
        auto written = pwrite(marker, &code, 1, 0);
        (void)written;
    }
}
inline void onFault(int sig) {
    record(sig == SIGSEGV ? 1 : sig == SIGABRT ? 2 : sig == SIGILL ? 3 : sig == SIGFPE ? 4 : 5);
    // SA_RESETHAND restores the system handler. No allocation, locks or networking.
    if (raise(sig) != 0)
        _exit(128 + sig);
}
inline void arm() {
    const char *root = std::getenv("STATE_DIRECTORY");
    if (!root || !*root) root = std::getenv("XDG_STATE_HOME");
    const char *home = std::getenv("HOME");
    std::filesystem::path base;
    if (root && root[0] == '/')
        base = root;
    else if (home && home[0] == '/')
        base = std::filesystem::path(home) / ".local/state";
    if (base.empty() || base == "/")
        return;
    // Walk from a pinned root. Never follow a redirected state component.
    for (const auto &part : base)
        if (part == ".." || part == ".")
            return;
    constexpr int flags = O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW | O_PATH;
    int dir = open("/", flags);
    if (dir < 0)
        return;
    for (const auto &part : base.relative_path() / "OpenBHD") {
        if (part.empty() || part.has_parent_path() || part == "." || part == "..") {
            close(dir);
            return;
        }
        int child = openat(dir, part.c_str(), flags);
        if (child < 0 && errno == ENOENT &&
            (!mkdirat(dir, part.c_str(), 0700) || errno == EEXIST))
            child = openat(dir, part.c_str(), flags);
        close(dir);
        if (child < 0)
            return;
        dir = child;
    }
    struct stat info{};
    if (!fstat(dir, &info) && info.st_uid == geteuid() && !(info.st_mode & 0022))
        marker =
            openat(dir, "server.fault", O_CREAT | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC | O_RDWR, 0600);
    close(dir);
    if (marker < 0)
        return;
    if (fstat(marker, &info) || !S_ISREG(info.st_mode) || info.st_uid != geteuid() ||
        info.st_nlink != 1 || (info.st_mode & 0077)) {
        close(marker);
        marker = -1;
        return;
    }
    unsigned char code = 0;
    if (pread(marker, &code, 1, 0) == 1 && reason(code))
        previous = code;
    struct sigaction set{};
    sigemptyset(&set.sa_mask);
    set.sa_flags = SA_RESETHAND;
    set.sa_handler = onFault;
    for (int sig : {SIGSEGV, SIGABRT, SIGILL, SIGFPE, SIGBUS})
        sigaction(sig, &set, nullptr);
}
inline size_t ignoreResponse(char *, size_t unit, size_t n, void *) { return unit * n; }
inline bool post(const std::string &body) {
    auto *curl = curl_easy_init();
    if (!curl)
        return false;
    auto url = std::string("https://") + host + endpoint;
    auto *headers = curl_slist_append(nullptr, "Content-Type: application/x-sentry-envelope");
    long status = 0;
    bool ok = headers && curl_easy_setopt(curl, CURLOPT_URL, url.c_str()) == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers) == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_POSTFIELDS, body.c_str()) == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_PROXY, "") == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L) == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_TIMEOUT, 10L) == CURLE_OK &&
              curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, ignoreResponse) == CURLE_OK &&
              curl_easy_perform(curl) == CURLE_OK &&
              curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status) == CURLE_OK && status >= 200 &&
              status < 300;
    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);
    return ok;
}
#endif
inline std::string payload() {
    if (!pending())
        return {};
    // Construct from constants only. Never serialize raw marker bytes, paths,
    // arbitrary error text, stack memory, environment or a global SDK scope.
    auto title = preview();
#ifdef OPENBHD_NATIVE_SDK
    auto value = sentry_value_new_string(title.c_str());
    char *json = sentry_value_to_json(value);
    sentry_value_decref(value);
    if (!json)
        return {};
    std::string quoted(json);
    sentry_free(json);
#else
    std::string quoted = "\"" + title + "\"";
#endif
    std::random_device rng;
    std::string id;
    for (int i = 0; i < 32; ++i)
        id.push_back("0123456789abcdef"[rng() & 15]);
    return "{\"event_id\":\"" + id +
           "\"}\n{\"type\":\"event\"}\n{\"platform\":\"native\",\"level\":\"fatal\",\"message\":" +
           quoted + "}\n";
}
inline void discard() {
    if (!pending())
        return;
    record(0);
    previous = 0;
}
inline bool send() try {
    auto data = payload();
    if (data.empty() || !post(data))
        return false;
    discard();
    return true;
} catch (...) {
    return false;
}
inline void start() noexcept {
    if (disabled())
        return;
    try {
        arm();
    } catch (...) {
        return;
    }
}
inline int review() {
    if (!pending()) {
        std::puts("No pending report.");
        return 0;
    }
    std::printf("%s\nSend only this summary to Sentry? The service sees your network IP.\nType SEND to "
                "submit, DELETE to discard, or press Enter to keep it local.\n",
                preview().c_str());
    std::fflush(stdout);
    char input[16]{};
    if (!std::fgets(input, sizeof(input), stdin))
        return 0;
    if (!std::strcmp(input, "DELETE\n"))
        discard();
    if (std::strcmp(input, "SEND\n"))
        return 0;
    bool ok = send();
    std::puts(ok ? "Report accepted." : "Report not sent. Kept locally.");
    return ok ? 0 : 1;
}
#ifdef _WIN32
inline void prompt() {
    if (!pending())
        return;
    auto text = preview() + "\n\nSend this summary to Sentry? The service sees your network IP.\nYes "
                            "sends once. No discards. Cancel keeps it local.";
    int result = MessageBoxA(nullptr, text.c_str(), "OpenBHD crash report",
                             MB_YESNOCANCEL | MB_DEFBUTTON3 | MB_ICONQUESTION);
    if (result == IDNO)
        discard();
    if (result == IDYES && !send())
        MessageBoxA(nullptr, "Report not sent. Kept locally.", "OpenBHD", MB_OK);
}
#endif
#endif
} // namespace crash
