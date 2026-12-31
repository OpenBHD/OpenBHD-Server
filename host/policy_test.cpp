#include "admin.hpp"

int main() try {
    using namespace host;
    [[maybe_unused]] Sockets sockets;
    Policy policy;
    require(validIP("127.0.0.1") && !validIP("127.0.0.256") && !validIP("localhost"),
            "Expected numeric IPv4 addresses");
    policy.denied.insert("192.0.2.3");
    require(!policy.admit(0, "192.0.2.3") && policy.addresses[0].empty(), "Banned guest accepted");
    require(policy.admit(0, "192.0.2.4"), "Cannot admit a new guest");
    Input movement;
    movement.f = 1;
    movement.held = true;
    for (int i = 0; i < 300; ++i) policy.validate(0, movement);
    Input flood;
    flood.actions = (1u << int(bhd::Action::View)) - 2;
    policy.validate(0, flood);
    policy.validate(1, flood);
    bool blocked = false;
    try {
        policy.validate(0, flood);
    } catch (const std::runtime_error &) {
        blocked = true;
    }
    require(blocked && policy.rejected == 2, "Missing command rate enforcement");
    policy.budget[0].last -= std::chrono::seconds(2);
    policy.validate(0, flood);
    Input conflict;
    conflict.actions = (1u << int(bhd::Action::Stand)) | (1u << int(bhd::Action::Prone));
    conflict.f = 1;
    policy.filter(2, conflict);
    require(!conflict.actions && conflict.f == 1 && policy.violations[2] == 1, "Conflicting stances accepted");
    for (int i = 0; i < 12; ++i) {
        Input tap;
        tap.pressed = true;
        policy.filter(2, tap);
        require(tap.pressed, "Normal taps were suppressed");
    }
    Input excess;
    excess.held = excess.pressed = true;
    policy.filter(2, excess);
    require(!excess.held && !excess.pressed && policy.violations[2] == 2, "Excess taps accepted");
    policy.budget[2].last -= std::chrono::seconds(1);
    excess.pressed = true;
    policy.filter(2, excess);
    require(excess.pressed, "Budget did not replenish");
    policy.frozen[0] = true;
    movement.help = true;
    policy.filter(0, movement);
    require(!movement.f && !movement.held && !movement.help, "Frozen player still has controls");
    unsigned slot = 0;
    require(rosterNumber("32", slot) && slot == maxPlayers && !rosterNumber("33", slot) &&
                !rosterNumber("3:", slot) && !rosterNumber("01", slot),
            "Invalid player ID handling");
    require(policy.admit(31, "192.0.2.6"), "Last slot unavailable");
    policy.frozen[31] = true;
    movement.f = 1;
    policy.filter(31, movement);
    require(!movement.f && !policy.frozen[30], "Last slot freeze failed");
    Arena dm;
    dm.mode = 1;
    dm.frags[31] = 10;
    dm.score(maxPlayers);
    require(dm.finished && dm.winner == 32, "Last slot deathmatch win not recorded");
    Arena tdm;
    tdm.mode = 2;
    tdm.remaining = 60;
    tdm.frags[1] = 5;
    tdm.frags[31] = 5;
    tdm.frags[30] = 9;
    tdm.score(maxPlayers);
    require(tdm.finished && tdm.winner == 2, "Last slot team score not counted");
    policy.locked = true;
    require(!policy.admit(3, "192.0.2.5"), "Locked lobby accepted a guest");
    return 0;
} catch (const std::exception &error) {
    std::cerr << error.what() << std::endl;
    return 1;
}
