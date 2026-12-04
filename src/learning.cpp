#include "clio/learning.hpp"

#include <cmath>
#include <stdexcept>

namespace clio {

Learning::Learning(Time start, Settings settings)
    : settings_(settings), start_(start), last_time_(start) {
    if (settings_.tolerance < Time::zero() ||
        settings_.escalation[0] <= Time::zero() ||
        settings_.escalation[0] > settings_.escalation[1] ||
        settings_.escalation[1] > settings_.escalation[2] ||
        !std::isfinite(settings_.head_turn_threshold_degrees) ||
        settings_.head_turn_threshold_degrees < 0 ||
        settings_.head_turn_threshold_degrees > 180 ||
        (settings_.working_direction_degrees &&
         !std::isfinite(*settings_.working_direction_degrees))) {
        throw std::invalid_argument("invalid learning settings");
    }
}

Reason Learning::classify(const Observation& observation) const {
    if (observation.present == false) {
        return Reason::absent;
    }
    if (observation.head_yaw_degrees && settings_.working_direction_degrees &&
        std::isfinite(*observation.head_yaw_degrees) &&
        std::abs(std::remainder(*observation.head_yaw_degrees -
                                    *settings_.working_direction_degrees,
                                360.0)) > settings_.head_turn_threshold_degrees) {
        return Reason::head_turned;
    }
    if (observation.phone_visible == true) {
        return Reason::phone;
    }
    if (observation.eyes_closed == true && observation.head_upright == true) {
        return Reason::eyes_closed;
    }
    if (observation.gaze_away == true) {
        return Reason::gaze_away;
    }
    return Reason::none;
}

void Learning::check_time(Time now) const {
    if (now < last_time_) {
        throw std::invalid_argument("timestamps must be nondecreasing");
    }
}

Status Learning::observe(const Observation& observation) {
    if (finished_) {
        throw std::logic_error("learning has finished");
    }
    check_time(observation.timestamp);
    const Reason next = classify(observation);
    if (reason_ == Reason::none && next != Reason::none) {
        interruption_start_ = observation.timestamp;
    } else if (reason_ != Reason::none && next == Reason::none) {
        const Time duration = observation.timestamp - *interruption_start_;
        if (duration >= settings_.tolerance) {
            deducted_ += duration;
        }
        interruption_start_.reset();
    }
    reason_ = next;
    last_time_ = observation.timestamp;
    return status(last_time_);
}

Status Learning::status(Time now) const {
    check_time(now);
    if (finished_ && now != last_time_) {
        throw std::logic_error("learning has finished");
    }
    Status result;
    result.reason = reason_;
    result.finished = finished_;
    Time deducted = deducted_;
    if (interruption_start_) {
        result.interruption_time = now - *interruption_start_;
        if (result.interruption_time >= settings_.tolerance) {
            deducted += result.interruption_time;
        }
        for (Time threshold : settings_.escalation) {
            if (result.interruption_time >= threshold) {
                ++result.escalation_level;
            }
        }
    }
    result.learning_time = now - start_ - deducted;
    return result;
}

Status Learning::finish(Time now) {
    if (finished_) {
        throw std::logic_error("learning has finished");
    }
    Observation end;
    end.timestamp = now;
    observe(end);
    finished_ = true;
    return status(now);
}

} // namespace clio
