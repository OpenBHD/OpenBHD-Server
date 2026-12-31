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
    return 0;
} catch (const std::exception &error) {
    std::cerr << error.what() << std::endl;
    return 1;
}
