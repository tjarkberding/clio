#include "clio/learning.hpp"

#include <chrono>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <stdexcept>

using namespace std::chrono_literals;
using namespace clio;

void check(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        std::exit(1);
    }
}

Observation at(Time time) {
    Observation observation;
    observation.timestamp = time;
    return observation;
}

void tolerance_and_reset() {
    Learning learning(0s);
    auto phone = at(5s);
    phone.phone_visible = true;
    learning.observe(phone);
    check(learning.status(14999ms).learning_time == 14999ms, "short interruption counts as learning");
    auto normal = at(14999ms);
    auto state = learning.observe(normal);
    check(state.learning_time == 14999ms && state.reason == Reason::none &&
              state.interruption_time == 0s && state.escalation_level == 0,
          "short interruption resets without deduction");

    phone.timestamp = 20s;
    learning.observe(phone);
    state = learning.status(30s);
    check(state.learning_time == 20s && state.interruption_time == 10s &&
              state.escalation_level == 1, "exact tolerance deducts from beginning");
    check(learning.status(39999ms).escalation_level == 1, "before second level");
    check(learning.status(40s).escalation_level == 2, "second level at 20 seconds");
    check(learning.status(59999ms).escalation_level == 2, "before third level");
    check(learning.status(60s).escalation_level == 3, "third level at 40 seconds");
    normal.timestamp = 61s;
    state = learning.observe(normal);
    check(state.learning_time == 20s && state.reason == Reason::none &&
              state.interruption_time == 0s && state.escalation_level == 0,
          "return retains full deduction and resets escalation");
    check(learning.finish(66s).learning_time == 25s, "learning resumes after return");
}

void causes_and_unknowns() {
    Settings settings;
    settings.working_direction_degrees = 170;
    Learning learning(0s, settings);
    auto observation = at(0s);
    check(learning.observe(observation).reason == Reason::none, "unknown fields do not distract");
    observation.timestamp = 1s;
    observation.head_yaw_degrees = -175;
    check(learning.observe(observation).reason == Reason::none, "yaw wraps around 180 degrees");
    observation.timestamp = 2s;
    observation.head_yaw_degrees = -150;
    check(learning.observe(observation).reason == Reason::head_turned, "head turn relative to working direction");
    observation.timestamp = 3s;
    observation.present = false;
    observation.phone_visible = true;
    check(learning.observe(observation).reason == Reason::absent, "absence takes precedence");
    check(learning.status(12s).interruption_time == 10s, "changing cause keeps interruption continuous");
    observation.timestamp = 13s;
    observation.present.reset();
    observation.head_yaw_degrees.reset();
    check(learning.observe(observation).reason == Reason::phone, "known phone counts with unknown presence");
    observation.timestamp = 14s;
    observation.phone_visible.reset();
    observation.eyes_closed = true;
    check(learning.observe(observation).reason == Reason::none, "unknown upright position does not establish dozing");
    observation.timestamp = 15s;
    observation.head_upright = false;
    check(learning.observe(observation).reason == Reason::none, "lowered head with closed eyes is not dozing");
    observation.timestamp = 16s;
    observation.head_upright = true;
    check(learning.observe(observation).reason == Reason::eyes_closed, "closed eyes and upright head distract");
    observation.timestamp = 17s;
    observation.eyes_closed.reset();
    observation.gaze_away = true;
    check(learning.observe(observation).reason == Reason::gaze_away, "known averted gaze distracts");
    observation.timestamp = 18s;
    observation.gaze_away.reset();
    observation.head_yaw_degrees = std::numeric_limits<double>::quiet_NaN();
    check(learning.observe(observation).reason == Reason::none, "non-finite yaw is unknown");
    check(learning.finish(20s).learning_time == 8s, "only qualifying continuous interruption is deducted");
}

void configuration_and_boundaries() {
    Settings settings;
    settings.tolerance = 2s;
    settings.escalation = {1s, 2s, 4s};
    Learning learning(100s, settings);
    auto observation = at(101s);
    observation.present = false;
    learning.observe(observation);
    check(learning.status(102s).escalation_level == 1 &&
              learning.status(102s).learning_time == 2s, "independent configurable thresholds");
    check(learning.status(103s).learning_time == 1s, "configured tolerance at boundary");
    auto result = learning.finish(105s);
    check(result.finished && result.learning_time == 1s && result.escalation_level == 0,
          "finish closes and deducts active interruption");
    bool rejected = false;
    try {
        learning.observe(at(106s));
    } catch (const std::logic_error&) {
        rejected = true;
    }
    check(rejected, "observations after finish are rejected");

    Learning ordered(0s);
    ordered.observe(at(5s));
    rejected = false;
    try {
        ordered.observe(at(4s));
    } catch (const std::invalid_argument&) {
        rejected = true;
    }
    check(rejected && ordered.status(5s).learning_time == 5s, "out-of-order input is rejected without mutation");
    settings.escalation = {2s, 1s, 4s};
    rejected = false;
    try {
        Learning invalid(0s, settings);
    } catch (const std::invalid_argument&) {
        rejected = true;
    }
    check(rejected, "invalid settings are rejected");
}

void separate_interruptions() {
    Learning learning(0s);
    auto phone = at(1s);
    phone.phone_visible = true;
    learning.observe(phone);
    check(learning.observe(at(11s)).learning_time == 1s, "completed interruption at exact tolerance is deducted");
    phone.timestamp = 12s;
    learning.observe(phone);
    check(learning.observe(at(21999ms)).learning_time == 11999ms,
          "separate short interruption is not deducted");
    phone.timestamp = 22s;
    learning.observe(phone);
    check(learning.finish(32s).learning_time == 12s, "separate qualifying interruptions accumulate");
}

int main() {
    tolerance_and_reset();
    causes_and_unknowns();
    configuration_and_boundaries();
    separate_interruptions();
    std::cout << "Learning logic tests passed\n";
}
