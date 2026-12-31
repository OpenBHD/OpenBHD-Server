// An idle practice opponent for the range. Use the real client decoder,
// movement and score checks. No injected health, hits or match outcomes.
#include "coop.hpp"
#include <chrono>
#include <iostream>
#include <thread>

int main(int argc, char **argv) try {
    using namespace bhd::coop;
    require(argc == 3, "Expected GAME PORT");
    Match game(argv[1], false, {"127.0.0.1", argv[2]}, true);
    require(game.arena.mode == 1 && game.count == 2 && game.local == 0, "Invalid bot match");
    auto terrain = bhd::loadTerrain(argv[1], game.map);
    game.begin(argv[1], terrain);
    auto start = std::chrono::steady_clock::now();
    while (!game.arena.finished) {
        require(std::chrono::steady_clock::now() - start < std::chrono::seconds(25), "No bot score");
        Input idle;
        idle.heading = 90;
        bool shot = false;
        if (!game.update(terrain, .025, idle, shot))
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    require(game.arena.winner == 2 && game.arena.frags[1] == 1 && game.arena.deaths[0] == 1,
            "Bot score mismatch");
    require(game.players[1].rifle.magazine < game.players[1].rifle.capacity, "Bot did not expend ammunition");
    std::cout << "Practice bot victory at tick " << game.tick << std::endl;
} catch (const std::exception &error) {
    std::cerr << error.what() << std::endl;
    return 1;
}
