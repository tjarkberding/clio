#pragma once

#include <array>
#include <chrono>
#include <optional>

namespace clio {

using Time = std::chrono::milliseconds;

struct Observation {
    Time timestamp{};
    std::optional<bool> present;
    std::optional<double> head_yaw_degrees;
    std::optional<bool> phone_visible;
    std::optional<bool> eyes_closed;
    std::optional<bool> head_upright;
    std::optional<bool> gaze_away;
};

struct Settings {
    Time tolerance{10000};
    std::array<Time, 3> escalation{Time{10000}, Time{20000}, Time{40000}};
    std::optional<double> working_direction_degrees;
    double head_turn_threshold_degrees = 30.0;
};

enum class Reason { none, absent, head_turned, phone, eyes_closed, gaze_away };

struct Status {
    Time learning_time{};
    Time interruption_time{};
    Reason reason = Reason::none;
    int escalation_level = 0;
    bool finished = false;
};

class Learning {
public:
    explicit Learning(Time start, Settings settings = {});

    Status observe(const Observation& observation);
    Status status(Time now) const;
    Status finish(Time now);

private:
    Reason classify(const Observation& observation) const;
    void check_time(Time now) const;

    Settings settings_;
    Time start_;
    Time last_time_;
    Time deducted_{};
    std::optional<Time> interruption_start_;
    Reason reason_ = Reason::none;
    bool finished_ = false;
};

} // namespace clio
