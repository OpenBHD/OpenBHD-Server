#pragma once
#include "admin.hpp"
#include "raster.hpp"

namespace host {
using bhd::Player;
using bhd::Terrain;
using bhd::Vertex;

// Bot decisions create controls only. Damage, reloads, collisions, respawn and
// casualty recovery take exactly the same simulation path as human inputs.
struct Bot {
    static constexpr double degrees = 57.29577951308232;
    double time = 0, scan = 0, react = 0, reload = 0;
    double route = 0, sidestep = 0, previousX = 0, previousY = 0;
    Vertex target{};
    int tracking = -1;
    bool trigger = false;

    static bool visible(const bhd::Scene &scene, const Terrain &t, Vertex origin, Vertex at, int skip) {
        auto ray = at - origin;
        double distance = std::sqrt(dot(ray, ray));
        if (distance < .2 || distance > 120)
            return false;
        ray = ray * (1. / distance);
        for (double along = .5; along < distance; along += .75) {
            auto p = origin + ray * along;
            if (t.height(p.x, p.y) > p.z)
                return false;
        }
        auto world = scene.world();
        if (!world)
            return false;
        for (const auto &obj : world->objects) {
            if (!obj.visible || obj.object == skip || !obj.mesh)
                continue;
            auto offset = origin - obj.position;
            auto closest = offset + ray * std::clamp(-dot(offset, ray), 0., distance);
            if (dot(closest, closest) > obj.radius * obj.radius)
                continue;
            auto eye = obj.local(offset), aim = obj.local(ray);
            for (const auto &tri : *obj.mesh)
                if (bhd::intersect(eye, aim, tri) < distance)
                    return false;
        }
        return true;
    }

    static Vertex eye(const Player &p) { return {p.x, p.y, p.z + p.eyeHeight()}; }

    void acquire(const Match &game, const Terrain &t, unsigned i, int skill) {
        const auto &me = game.players[i];
        auto origin = eye(me.player);
        double best = 55. + 20. * skill;
        int selected = -1;
        auto consider = [&](Vertex at, int id, int skip) {
            auto offset = at - origin;
            double range = std::hypot(offset.x, offset.y);
            if (range >= best ||
                std::abs(std::remainder(std::atan2(offset.x, offset.y) * degrees - me.player.heading,
                                        360.)) > 72.)
                return;
            if (visible(me.scene, t, origin, at, skip)) {
                best = range;
                selected = id;
                target = at;
            }
        };
        if (game.arena.enabled()) {
            for (unsigned j = 0; j < game.count; ++j) {
                auto &p = game.players[j].player;
                if (!p.alive || game.arena.side(j) == game.arena.side(i))
                    continue;
                consider({p.x, p.y, p.z + p.eyeHeight() * .7}, int(j), -1);
            }
        } else {
            const auto &positions = me.scene.positions();
            for (size_t k = game.map.actorStart; k < positions.size(); ++k) {
                const auto &a = positions[k];
                if (a.team != 2 || !a.alive || !me.scene.missionEvents().life.active(a.id) ||
                    !me.scene.missionEvents().life.alive(a.id))
                    continue;
                consider({a.x, a.y, a.z + 1.16}, int(k), int(k));
            }
        }
        if (tracking != selected)
            react = time + .68 - .15 * skill;
        tracking = selected;
        scan = time + .21 - skill * .04;
    }

    Input think(const Match &game, const Terrain &t, unsigned i, double dt, int skill) {
        const auto &s = game.players[i];
        const auto &p = s.player;
        Input input;
        input.heading = p.heading;
        if (s.ended() || game.introRemaining > 0) {
            tracking = -1;
            trigger = false;
            return input;
        }
        time += dt;
        auto location = eye(p);
        if (time >= scan)
            acquire(game, t, i, skill);
        bool fight = tracking >= 0 && time >= react;
        bool arena = game.arena.enabled();
        Vertex destination{};
        bool move = false;
        if (!arena) {
            // Stay close to a live human and prioritize nearby revives.
            double best = 1e10;
            for (unsigned j = 0; j < game.connected; j++) {
                const auto &human = game.players[j].player;
                double range = std::hypot(human.x - p.x, human.y - p.y);
                if (!human.alive) {
                    if (!game.revive || range > 20)
                        continue;
                    range -= 30;
                }
                if (range >= best)
                    continue;
                destination = eye(human);
                best = range;
                move = range < 0 || range > 3. + i;
            }
            if (game.aid[i].target) {
                input.help = true;
                trigger = false;
                return input;
            }
        } else {
            // Patrol towards an authored rival spawn, never an unseen player.
            unsigned other = (i + 1) % game.count;
            auto point = game.arena.start(t, other);
            destination = {point.x, point.y, point.z};
            move = true;
        }
        if (time >= route) {
            if (route && std::hypot(p.x - previousX, p.y - previousY) < .3)
                sidestep = time + 1.;
            previousX = p.x;
            previousY = p.y;
            route = time + 1.;
        }
        auto offset = (fight ? target : destination) - location;
        double range = std::hypot(offset.x, offset.y);
        bool detour = sidestep > time;
        double yaw = (fight || move) ? std::atan2(offset.x, offset.y) * degrees : p.heading;
        int side = std::fmod(time * .36 + i * .5, 2.) < 1 ? -1 : 1;
        if (!fight && detour && move)
            yaw += side * 61.;
        if (!fight && !move)
            yaw += side * dt * 36.;
        double turn = std::remainder(yaw - p.heading, 360.);
        double step = dt * (76. + 42. * skill);
        input.heading += std::clamp(turn, -step, step);
        if (fight) {
            double wobble = std::sin(time * 4.5 + i) * (1.7 - .48 * skill);
            input.heading += wobble * dt * 5.;
            input.pitch = std::clamp(std::atan2(offset.z, range) * degrees + wobble * .45, -45., 45.);
            input.sight = range > 14;
            bool fire = std::abs(turn) < 4 && s.rifle.magazine && !s.rifle.reload &&
                        std::fmod(time + .23 * i, 1.1) < .55 &&
                        !s.scene.friendlyInSight(t, p, input.pitch);
            input.held = fire;
            input.pressed = fire && !trigger;
            if (arena && range > 6 && range < 35)
                input.s = side;
            if (arena && range > 35)
                input.f = 1;
        } else if (move && std::abs(turn) < 55) {
            input.f = 1;
            if (detour)
                input.s = side;
        }
        trigger = input.held;
        if (time >= reload && !s.rifle.reload && s.rifle.reserve &&
            (!s.rifle.magazine || (!fight && s.rifle.magazine < s.rifle.capacity / 3))) {
            input.actions = 1u << int(bhd::Action::Reload);
            reload = time + 2.2;
        }
        return input;
    }
};

struct Dedicated final : Policy {
    std::array<Bot, maxPlayers> controllers{};
    Input bot(const Match &game, const Terrain &terrain, unsigned i, double dt) override {
        return controllers.at(i).think(game, terrain, i, dt, skill);
    }
};
} // namespace host
