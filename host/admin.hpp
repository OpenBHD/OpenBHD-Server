#pragma once

#include "coop.hpp"
#include <fstream>
#include <iostream>
#include <set>
#include <thread>
#ifdef _WIN32
#include <atomic>
#include <conio.h>
#include <memory>
#else
#include <poll.h>
#endif

namespace host {
using namespace bhd::coop;
using Clock = std::chrono::steady_clock;

inline void log(const std::string &text) {
    std::cout << "{\"event\":\"log\",\"message\":\"";
    for (unsigned char c : text) {
        if (c == '"' || c == '\\')
            std::cout << '\\';
        std::cout << (c >= 32 && c < 127 ? char(c) : '?');
    }
    std::cout << "\"}" << std::endl;
}

// Do not block a tick on an unfinished line from the controller.
class Console {
    std::string line;
    bool overflow = false;
    bool closed = false;
#ifdef _WIN32
    // A Unix pipe inherited by Wine may not support PeekNamedPipe.
    // The process owns one console. Keep a blocked reader off the tick thread
    // and give it ownership of its bounded queue until EOF or process exit.
    struct Pipe {
        unsigned char data[4096]{};
        std::atomic<unsigned> head{0}, tail{0};
        std::atomic<bool> stop{false};
    };
    std::shared_ptr<Pipe> pipe;
    int redirected(HANDLE input) {
        if (!pipe) {
            pipe = std::make_shared<Pipe>();
            std::thread([q = pipe, input] {
                while (!q->stop) {
                    unsigned pos = q->head.load();
                    unsigned next = (pos + 1) % 4096;
                    if (next == q->tail) {
                        Sleep(5);
                        continue;
                    }
                    DWORD count = 0;
                    if (!ReadFile(input, &q->data[pos], 1, &count, nullptr) || !count)
                        return;
                    q->head = next;
                }
            }).detach();
        }
        unsigned pos = pipe->tail.load();
        if (pos == pipe->head)
            return -1;
        int value = pipe->data[pos];
        pipe->tail = (pos + 1) % 4096;
        return value;
    }
#endif
    int next() {
        if (closed)
            return -1;
#ifdef _WIN32
        auto input = GetStdHandle(STD_INPUT_HANDLE);
        DWORD mode;
        if (GetConsoleMode(input, &mode))
            return _kbhit() ? _getche() : -1;
        return redirected(input);
#else
        pollfd f{STDIN_FILENO, POLLIN, 0};
        if (poll(&f, 1, 0) <= 0)
            return -1;
        unsigned char c;
        if (read(STDIN_FILENO, &c, 1) == 1)
            return c;
#endif
        closed = true;
        return -1;
    }

  public:
#ifdef _WIN32
    ~Console() {
        if (pipe)
            pipe->stop = true;
    }
#endif
    std::string command() {
        for (unsigned i = 0; i < 256; ++i) {
            int c = next();
            if (c < 0)
                break;
            if (c == '\n' || c == '\r') {
                auto result = overflow ? "invalid" : line;
                line.clear();
                overflow = false;
                if (!result.empty())
                    return result;
            } else if (c == 8 && !line.empty())
                line.pop_back();
            else if (line.size() < 128 && c >= 32 && c < 127)
                line += char(c);
            else
                overflow = true;
        }
        return {};
    }
};

inline bool validIP(const std::string &ip) {
    in_addr value{};
    char canonical[INET_ADDRSTRLEN]{};
    return inet_pton(AF_INET, ip.c_str(), &value) == 1 &&
           inet_ntop(AF_INET, &value, canonical, sizeof(canonical)) && ip == canonical;
}

struct Policy : HostPolicy {
    int skill = 2;
    bool locked = false;
    std::array<bool, maxPlayers> frozen{};
    std::array<unsigned, maxPlayers> violations{};

    std::array<std::string, maxPlayers> addresses;
    std::set<std::string> denied;
    unsigned rejected = 0;
    Clock::time_point lastJoin{};
    struct Budget {
        Clock::time_point last = Clock::now();
        double credits = 24., taps = 12.;
        Clock::time_point lastWarning{};
    };
    std::array<Budget, maxPlayers> budget;

    void load(const std::filesystem::path &path) {
        std::ifstream file(path);
        require(file.good(), "Cannot open ban list");
        std::string ip;
        while (std::getline(file, ip)) {
            if (!ip.empty() && ip.back() == '\r')
                ip.pop_back();
            if (ip.empty())
                continue;
            require(validIP(ip), "Invalid ban list address");
            denied.insert(ip);
        }
        require(file.eof(), "Cannot read ban list");
    }

    bool admit(unsigned slot, const std::string &ip) override {
        if (locked || denied.count(ip)) {
            ++rejected;
            return false;
        }
        lastJoin = Clock::now();
        addresses.at(slot) = ip;
        log("Connected P" + std::to_string(slot + 1) + " from " + ip);
        return true;
    }

    // A held trigger costs nothing. Edges and discrete actions have separate
    // budgets so a macro cannot flood toggles or empty the movement channel.
    bool spend(unsigned slot, const Input &in) {
        auto &b = budget.at(slot);
        auto now = Clock::now();
        double dt = std::chrono::duration<double>(now - b.last).count();
        b.credits = std::min(24., b.credits + 20. * dt);
        b.taps = std::min(12., b.taps + 15. * dt);
        b.last = now;
        int cost = 0;
        for (auto bits = in.actions; bits; bits &= bits - 1)
            ++cost;
        if (b.credits < cost || (in.pressed && b.taps < 1))
            return false;
        b.credits -= cost;
        if (in.pressed)
            --b.taps;
        return true;
    }

    void validate(unsigned slot, const Input &in) override {
        if (!spend(slot, in)) {
            ++rejected;
            throw std::runtime_error("Action rate exceeded by P" + std::to_string(slot + 1));
        }
    }

    void filter(unsigned slot, Input &in) override {
        if (frozen.at(slot)) {
            in = {};
            return;
        }
        // Use the canonical wire decoder's axis/angle bounds. Drop excessive
        // action edges before broadcasting, without disconnecting other peers.
        using A = bhd::Action;
        auto bit = [](A a) { return 1u << int(a); };
        auto multiple = [&](unsigned mask) {
            auto n = in.actions & mask;
            return n && (n & (n - 1));
        };
        bool overflow = !spend(slot, in);
        bool conflict = multiple(bit(A::Stand) | bit(A::Crouch) | bit(A::Prone)) ||
                        multiple(bit(A::Primary) | bit(A::Detonator) | bit(A::Charge));
        if (overflow || conflict) {
            in.actions = 0;
            in.pressed = false;
            in.held = false;
            ++rejected;
            ++violations[slot];
            auto &last = budget[slot].lastWarning;
            auto now = Clock::now();
            if (violations[slot] == 1 || now - last >= std::chrono::seconds(5)) {
                last = now;
                log("P" + std::to_string(slot + 1) +
                    (overflow ? " exceeded input budget" : " sent conflicting selections") +
                    ". Action suppressed.");
            }
        }
    }
};

// Decimal command arguments are at most two digits. Reject signs,
// whitespace and noncanonical slot IDs before accessing roster state.
inline bool rosterNumber(const std::string &text, unsigned &value) {
    if (text.empty() || text.size() > 2 || (text.size() > 1 && text.front() == '0') ||
        text.find_first_not_of("0123456789") != std::string::npos)
        return false;
    value = unsigned(std::stoi(text));
    return value <= maxPlayers;
}

inline bool control(const std::string &line, Policy &policy, const Match &match) {
    if (line == "stop")
        return false;
    if (line == "lock" || line == "unlock") {
        policy.locked = line == "lock";
        log(policy.locked ? "Admissions paused" : "Admissions resumed");
        return true;
    }
    if (line.size() == 7 && line.compare(0, 6, "skill ") == 0 && line[6] >= '1' && line[6] <= '3') {
        policy.skill = line[6] - '0';
        log("Bot skill " + line.substr(6));
        return true;
    }
    for (std::string op : {"freeze ", "unfreeze ", "kick "}) {
        unsigned id = 0;
        if (line.compare(0, op.size(), op) != 0 || !rosterNumber(line.substr(op.size()), id) ||
            !id || id > match.connected)
            continue;
        if (op == "kick ") {
            log("Removed P" + std::to_string(id) + ". Ending fixed roster session.");
            return false;
        }
        bool value = op == "freeze ";
        policy.frozen.at(id - 1) = value;
        log(std::string(value ? "Suspended inputs from P" : "Restored inputs from P") + std::to_string(id));
        return true;
    }
    if (line.find("ban ") == 0 || line.find("unban ") == 0) {
        auto ip = line.substr(line.find(' ') + 1);
        if (validIP(ip)) {
            if (line[0] == 'u') {
                policy.denied.erase(ip);
                log("Unbanned " + ip);
            } else {
                policy.denied.insert(ip);
                log("Banned " + ip);
                for (const auto &addr : policy.addresses)
                    if (addr == ip)
                        return false;
            }
            return true;
        }
    }
    log("Expected status, stop, lock, unlock, kick SLOT, freeze SLOT, unfreeze SLOT, skill LEVEL, ban IP "
        "or unban IP");
    return true;
}
} // namespace host
