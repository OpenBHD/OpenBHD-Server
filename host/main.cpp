#include "bots.hpp"
#include "sandbox.hpp"
#include "crash.hpp"

namespace host {
void stats(const Match &game, const Policy &policy, double seconds, double tps) {
    const auto result = game.players[0].scene.missionEvents().result;
    using Result = bhd::EventRuntime::Result;
    const auto &arena = game.arena;
    const char *mode = !arena.enabled() ? "coop" : arena.team(0) ? "tdm" : "dm";
    const char *outcome = arena.enabled() ? (arena.finished ? (arena.winner ? "win" : "draw") : "pending")
                          : result == Result::BlueWin ? "victory"
                          : result == Result::RedWin  ? "defeat"
                                                      : "pending";
    std::cout << "{\"event\":\"stats\",\"state\":\"" << (game.tick ? "playing" : "lobby")
              << "\",\"result\":\"" << outcome << "\",\"rate\":" << policy.rate << ",\"mode\":\"" << mode
              << "\",\"winner\":" << arena.winner << ",\"arena\":\"" << arena.name << "\""
              << ",\"remaining_seconds\":" << arena.remaining << ",\"frag_limit\":" << arena.fragLimit
              << ",\"time_limit\":" << arena.minutes << ",\"tick\":" << game.tick
              << ",\"seconds\":" << seconds << ",\"bots\":" << policy.bots
              << ",\"skill\":" << policy.skill << ",\"locked\":" << (policy.locked ? "true" : "false")
              << ",\"tps\":" << tps << ",\"rejected\":" << policy.rejected << ",\"players\":[";
    for (unsigned i = 0; i < game.count; ++i) {
        bool isBot = i >= game.count - policy.bots;
        if (i >= game.connected && !isBot)
            continue;
        const auto &s = game.players[i];
        if (i && (game.connected || i > game.count - policy.bots))
            std::cout << ',';
        std::cout << "{\"id\":" << i + 1 << ",\"ip\":\"" << (isBot ? "Bot" : policy.addresses[i])
                  << "\",\"bot\":" << (isBot ? "true" : "false")
                  << ",\"frozen\":" << (policy.frozen[i] ? "true" : "false")
                  << ",\"violations\":" << policy.violations[i] << ",\"health\":" << s.player.health
                  << ",\"ammo\":" << s.rifle.magazine << ",\"team\":" << arena.team(i)
                  << ",\"frags\":" << arena.frags[i] << ",\"deaths\":" << arena.deaths[i] << '}';
    }
    std::cout << "]}" << std::endl;
}

void serve(Match &game, Policy &policy, const bhd::Terrain &terrain) {
    Console console;
    double seconds = 0, tps = 0;
    unsigned lastTick = 0;
    auto last = Clock::now(), report = last;
    log("Listening on " + policy.bindIp + ":" + std::to_string(game.port));
    stats(game, policy, seconds, tps);
    for (;;) {
        auto line = console.command();
        if (!line.empty() && line != "status" && !control(line, policy, game))
            break;
        auto now = Clock::now();
        auto old = game.connected;
        bool fired = false;
        if (!game.tick && old && now - policy.lastJoin > std::chrono::minutes(5))
            throw std::runtime_error("Lobby timed out");
        auto previous = game.players[0].scene.missionEvents().result;
        bool advanced = false;
        try {
            advanced = game.update(terrain, std::chrono::duration<double>(now - last).count(), {}, fired);
        } catch (const std::exception &) {
            if (game.tick)
                stats(game, policy, seconds, tps);
            throw;
        }
        if (advanced)
            seconds += game.frameSeconds;
        // The final frame has already been sent to all participants.
        // Do not wait for a client disconnect to close a completed arena.
        if (game.arena.finished)
            break;
        last = now;
        double interval = std::chrono::duration<double>(now - report).count();
        if (interval >= 1) {
            tps = (game.tick - lastTick) / interval;
            lastTick = game.tick;
            report = now;
        }
        if (interval >= 1 || line == "status" || old != game.connected || (advanced && game.tick == 1) ||
            previous != game.players[0].scene.missionEvents().result)
            stats(game, policy, seconds, tps);
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
    stats(game, policy, seconds, tps);
    log("Session stopped");
}
} // namespace host

int main(int argc, char **argv) try {
    using namespace host;
    crash::start();
    if (argc == 2 && !std::strcmp(argv[1], "--crash-report")) return crash::review();
    require(argc >= 5, "Usage: openbhd-host GAME CODE PLAYERS PORT [--mode coop|dm|tdm] [--arena NAME] "
                       "[--frag-limit N] [--time-limit MINUTES] [--revive] [--bind IP] [--bans FILE] "
                       "[--map FILE.bms] [--rate HZ] [--bots N] [--skill 1..3]");
    obhd::harden();
    Dedicated policy;
    std::filesystem::path root = argv[1], bans;
    std::vector<std::filesystem::path> args{argv[2], argv[3], argv[4]};
    for (int i = 5; i < argc; ++i) {
        std::string flag = argv[i];
        if (flag == "--bind" && i + 1 < argc)
            policy.bindIp = argv[++i];
        else if ((flag == "--bots" || flag == "--skill") && i + 1 < argc) {
            std::string value = argv[++i];
            unsigned n = 0;
            require(rosterNumber(value, n) && (flag == "--bots" ? n < maxPlayers : n >= 1 && n <= 3),
                    "Invalid bot count or skill");
            if (flag == "--bots")
                policy.bots = n;
            else
                policy.skill = n;
        } else if (flag == "--bans" && i + 1 < argc)
            bans = argv[++i];
        else if ((flag == "--map" || flag == "--mode" || flag == "--frag-limit" ||
                  flag == "--time-limit" || flag == "--arena") &&
                 i + 1 < argc) {
            args.emplace_back(flag);
            args.emplace_back(argv[++i]);
        } else if (flag == "--rate" && i + 1 < argc) {
            std::string value = argv[++i];
            require(value == "32" || value == "40" || value == "64" || value == "125",
                    "Invalid send rate");
            policy.rate = unsigned(std::stoi(value));
        } else if (flag == "--revive")
            args.emplace_back(flag);
        else
            throw std::runtime_error("Unknown or incomplete option");
    }
    require(!policy.bindIp.empty(), "Missing bind address");
    Match game(root, true, args, false, &policy);
    if (!bans.empty())
        policy.load(bans);
    auto terrain = bhd::loadTerrain(root, game.map);
    game.begin(root, terrain);
    serve(game, policy, terrain);
    return 0;
} catch (const std::exception &e) {
    host::log(e.what());
    return 1;
}
