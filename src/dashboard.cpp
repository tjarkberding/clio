#include "dashboard.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <ctime>
#include <fstream>
#include <string>

namespace clio {
namespace {

constexpr Seconds observationLifetime = 5;
constexpr Seconds saveInterval = 15;
constexpr Seconds distractionTolerance = 10;
constexpr Seconds voiceThreshold = 20;
constexpr Seconds maxReportedDistraction = 24 * 60 * 60;

Json defaultSettings() {
    return {{"faceArt", "cat"}, {"shootingMode", false}, {"silentMode", false},
            {"active", true}, {"followFace", false}, {"focusMinutes", 25},
            {"breakMinutes", 5}, {"longBreakMinutes", 15}, {"rounds", 4}};
}

int maximumSettingValue(const std::string& key) {
    if (key == "rounds") return 12;
    if (key == "breakMinutes") return 60;
    if (key == "longBreakMinutes") return 120;
    return 180;
}

Json mergedSettings(const Json& current, const Json& patch) {
    if (!patch.is_object()) throw std::invalid_argument("Settings must be a JSON object.");
    Json next = current;
    for (const auto& [key, value] : patch.items()) {
        if (!current.contains(key)) throw std::invalid_argument("Unknown setting: " + key);
        if (key == "faceArt") {
            if (value != "cat" && value != "pixel" && value != "calm") {
                throw std::invalid_argument("faceArt must be cat, pixel, or calm.");
            }
        } else if (current.at(key).is_boolean()) {
            if (!value.is_boolean()) throw std::invalid_argument(key + " must be true or false.");
        } else {
            const auto maximum = maximumSettingValue(key);
            if (!value.is_number_integer() || value.get<Seconds>() < 1 || value.get<Seconds>() > maximum) {
                throw std::invalid_argument(key + " must be a whole number from 1 to " +
                                            std::to_string(maximum) + ".");
            }
        }
        next[key] = value;
    }
    return next;
}

std::tm localTime(Seconds seconds) {
    const auto value = static_cast<std::time_t>(seconds);
    std::tm local{};
#ifdef _WIN32
    localtime_s(&local, &value);
#else
    localtime_r(&value, &local);
#endif
    return local;
}

std::string dateKey(const std::tm& day) {
    char date[16]{};
    std::strftime(date, sizeof(date), "%Y-%m-%d", &day);
    return date;
}

Seconds midnight(std::tm day, int offset) {
    day.tm_hour = day.tm_min = day.tm_sec = 0;
    day.tm_mday += offset;
    day.tm_isdst = -1;
    return static_cast<Seconds>(std::mktime(&day));
}

Json readFace(const Json& observation) {
    if (!observation.is_object() || !observation.contains("x") || !observation.contains("y")) {
        throw std::invalid_argument("An observation needs x and y coordinates or two null values.");
    }
    for (const auto& [key, value] : observation.items()) {
        if (key != "x" && key != "y" && key != "productive" && key != "distractionSeconds") {
            throw std::invalid_argument("Unknown observation field: " + key);
        }
    }
    const auto& x = observation.at("x");
    const auto& y = observation.at("y");
    if (x.is_null() && y.is_null()) return nullptr;
    if (!x.is_number() || !y.is_number() || std::abs(x.get<double>()) > 1 || std::abs(y.get<double>()) > 1) {
        throw std::invalid_argument("x and y must both be between -1 and 1, or both be null.");
    }
    return {{"x", x}, {"y", y}};
}

} // namespace

Dashboard::Dashboard(std::filesystem::path dataDirectory, bool demo,
                     std::filesystem::path audioDirectory, std::optional<std::string> playbackDevice,
                     bool companionTracking)
    : file_(dataDirectory / "dashboard.json"), demo_(demo), companionTracking_(companionTracking),
      settings_(defaultSettings()),
      voicePlayback_(std::move(audioDirectory), std::move(playbackDevice)) {
    std::filesystem::create_directories(dataDirectory);
    load();
}

const char* Dashboard::phaseName(Phase phase) {
    switch (phase) {
        case Phase::focus: return "focus";
        case Phase::rest: return "break";
        case Phase::longRest: return "longBreak";
        case Phase::idle: return "idle";
    }
    return "idle";
}

void Dashboard::load() {
    if (!std::filesystem::exists(file_)) return;
    std::ifstream input(file_);
    if (!input) throw std::runtime_error("Could not read dashboard data.");
    Json saved;
    input >> saved;
    settings_ = mergedSettings(settings_, saved.at("settings"));
    days_ = saved.at("days");
    measuredBlocks_ = saved.value("measuredBlocks", Json::object());
    lastBlockId_ = saved.value("lastBlockId", Seconds{0});
    const auto& timer = saved.at("timer");
    const auto phase = timer.at("phase").get<std::string>();
    if (phase == "idle") return;
    if (phase == "focus") timer_.phase = Phase::focus;
    else if (phase == "break") timer_.phase = Phase::rest;
    else if (phase == "longBreak") timer_.phase = Phase::longRest;
    else throw std::runtime_error("Saved timer has an invalid phase.");
    timer_.started = timer.at("started").get<Seconds>();
    timer_.accounted = timer.at("accounted").get<Seconds>();
    timer_.duration = timer.at("duration").get<Seconds>();
    timer_.round = timer.at("round").get<int>();
    timer_.counted = timer.at("counted").get<bool>();
    timer_.blockId = timer.value("blockId", Seconds{0});
    timer_.cycle = mergedSettings(settings_, timer.at("cycle"));
    if (timer_.duration <= 0 || timer_.accounted < timer_.started ||
        timer_.accounted > timer_.started + timer_.duration || timer_.round < 1 ||
        timer_.round > timer_.cycle.at("rounds").get<int>()) {
        throw std::runtime_error("Saved timer is invalid.");
    }
}

void Dashboard::persist(Seconds now) {
    auto temporary = file_;
    temporary += ".tmp";
    const Json saved = {
        {"settings", settings_}, {"days", days_},
        {"measuredBlocks", measuredBlocks_}, {"lastBlockId", lastBlockId_},
        {"timer", {{"phase", phaseName(timer_.phase)}, {"started", timer_.started},
                   {"accounted", timer_.accounted}, {"duration", timer_.duration},
                   {"round", timer_.round}, {"counted", timer_.counted}, {"blockId", timer_.blockId},
                   {"cycle", timer_.cycle}}}
    };
    {
        std::ofstream output(temporary, std::ios::trunc);
        output << saved.dump(2) << '\n';
        output.close();
        if (!output) throw std::runtime_error("Could not save dashboard data.");
    }
    std::filesystem::rename(temporary, file_);
    dirty_ = false;
    lastSaved_ = now;
}

void Dashboard::maybePersist(Seconds now) {
    if (dirty_ && (now - lastSaved_ >= saveInterval || timer_.phase == Phase::idle)) persist(now);
}

void Dashboard::creditFocus(Seconds from, Seconds until) {
    if (observation_ && observation_->productive == false) {
        from = std::max(from, observation_->time + observationLifetime);
    }
    while (from < until) {
        const auto day = localTime(from);
        const auto edge = std::min(until, midnight(day, 1));
        if (edge <= from) throw std::runtime_error("Could not determine the next calendar day.");
        auto& current = days_[dateKey(day)];
        if (current.is_null()) current = {{"seconds", 0}, {"sessions", 0}};
        current["seconds"] = current.at("seconds").get<Seconds>() + edge - from;
        if (!timer_.counted) {
            current["sessions"] = current.at("sessions").get<int>() + 1;
            timer_.counted = true;
        }
        from = edge;
    }
}

void Dashboard::transition(Seconds now) {
    resetVoice();
    switch (timer_.phase) {
        case Phase::focus:
            closeMeasuredBlock(now);
            if (timer_.round >= timer_.cycle.at("rounds").get<int>()) {
                timer_.phase = Phase::longRest;
                timer_.duration = timer_.cycle.at("longBreakMinutes").get<int>() * 60;
            } else {
                timer_.phase = Phase::rest;
                timer_.duration = timer_.cycle.at("breakMinutes").get<int>() * 60;
            }
            break;
        case Phase::rest:
            timer_.phase = Phase::focus;
            timer_.duration = timer_.cycle.at("focusMinutes").get<int>() * 60;
            ++timer_.round;
            break;
        case Phase::longRest:
        case Phase::idle:
            timer_ = {};
            return;
    }
    timer_.started = timer_.accounted = now;
    timer_.counted = false;
    startMeasuredBlock();
}

void Dashboard::startMeasuredBlock() {
    if (!companionTracking_ || timer_.phase != Phase::focus || timer_.blockId) return;
    timer_.blockId = ++lastBlockId_;
    measuredBlocks_[std::to_string(timer_.blockId)] = {
        {"start", timer_.started}, {"end", timer_.started + timer_.duration},
        {"observedAt", 0}, {"seconds", 0}
    };
    dirty_ = true;
}

void Dashboard::closeMeasuredBlock(Seconds now) {
    if (!timer_.blockId) return;
    auto& block = measuredBlocks_.at(std::to_string(timer_.blockId));
    block["end"] = std::clamp(now, block.at("start").get<Seconds>(), block.at("end").get<Seconds>());
    timer_.blockId = 0;
}

Json Dashboard::activeBlock() const {
    if (!companionTracking_ || !timer_.blockId) return nullptr;
    const auto& block = measuredBlocks_.at(std::to_string(timer_.blockId));
    return {{"id", timer_.blockId}, {"endsAt", block.at("end")}, {"learningSeconds", block.at("seconds")}};
}

void Dashboard::resetVoice() {
    distraction_.reset();
    cue_.reset();
    voicePlayback_.stopReminder();
}

void Dashboard::updateVoice(Seconds now, bool newObservation) {
    if (!distraction_) return;
    if (timer_.phase != Phase::focus || !observation_ || observation_->productive != false ||
        now >= observation_->time + observationLifetime) {
        resetVoice();
        return;
    }
    if (!settings_.at("active").get<bool>() || settings_.at("silentMode").get<bool>()) {
        distraction_->handled = true;
        cue_.reset();
        voicePlayback_.stopReminder();
        return;
    }
    if (newObservation && !distraction_->handled && now - distraction_->started >= voiceThreshold) {
        distraction_->handled = true;
        const auto absent = detection_ ? detection_->reason == "absent" : observation_->face.is_null();
        cue_ = absent ? VoiceCue::returnToDesk : VoiceCue::refocus;
        ++voiceSequence_;
        voicePlayback_.play(*cue_);
    }
}

void Dashboard::advance(Seconds now) {
    startMeasuredBlock();
    while (timer_.phase != Phase::idle && now >= timer_.accounted) {
        const auto end = timer_.started + timer_.duration;
        const auto until = std::min(now, end);
        if (timer_.phase == Phase::focus && !companionTracking_) creditFocus(timer_.accounted, until);
        dirty_ = dirty_ || until != timer_.accounted;
        timer_.accounted = until;
        if (until != end) break;
        transition(end);
        dirty_ = true;
    }
}

Json Dashboard::statistics(Seconds now) const {
    const auto local = localTime(now);
    const auto today = dateKey(local);
    const int mondayOffset = -(local.tm_wday + 6) % 7;
    constexpr std::array<int, 7> demoMinutes{90, 120, 105, 135, 150, 0, 0};
    constexpr std::array<int, 7> demoSessions{3, 4, 3, 4, 5, 0, 0};
    Json days = Json::array();
    Seconds weekSeconds = 0;
    Seconds todaySeconds = 0;
    int sessions = 0;
    Json measuredDays = Json::object();
    if (companionTracking_) {
        for (const auto& block : measuredBlocks_) {
            const auto seconds = block.at("seconds").get<Seconds>();
            if (!seconds) continue;
            const auto date = dateKey(localTime(block.at("start").get<Seconds>()));
            const auto day = measuredDays.value(date, Json::object());
            measuredDays[date] = {{"seconds", day.value("seconds", Seconds{0}) + seconds},
                                  {"sessions", day.value("sessions", 0) + 1}};
        }
    }
    const auto& totals = companionTracking_ ? measuredDays : days_;
    for (int i = 0; i < 7; ++i) {
        const auto date = dateKey(localTime(midnight(local, mondayOffset + i)));
        const auto entry = totals.value(date, Json::object());
        const auto seconds = entry.value("seconds", Seconds{0});
        days.push_back({{"date", date}, {"seconds", seconds}});
        weekSeconds += seconds;
        sessions += entry.value("sessions", 0);
        if (date == today) todaySeconds = seconds;
    }
    const bool sample = demo_ && weekSeconds == 0;
    if (sample) {
        for (std::size_t i = 0; i < demoMinutes.size(); ++i) {
            const Seconds seconds = demoMinutes[i] * 60;
            days[i]["seconds"] = seconds;
            weekSeconds += seconds;
            sessions += demoSessions[i];
            if (days[i]["date"] == today) todaySeconds = seconds;
        }
    }
    return {{"weekSeconds", weekSeconds}, {"todaySeconds", todaySeconds}, {"todayDate", today},
            {"sessions", sessions}, {"days", std::move(days)}, {"demo", sample}};
}

Json Dashboard::stateLocked(Seconds now) const {
    const bool connected = observation_ && now < observation_->time + observationLifetime;
    Json face = nullptr;
    if (connected && settings_.at("active").get<bool>() && settings_.at("followFace").get<bool>()) {
        face = observation_->face;
    }
    const auto remaining = std::clamp(timer_.started + timer_.duration - now, Seconds{0}, timer_.duration);
    const auto block = activeBlock();
    Json detection = nullptr;
    if (connected && detection_) {
        detection = {{"present", detection_->present}, {"reason", detection_->reason},
                     {"interruptionSeconds", detection_->interruption}, {"escalationLevel", detection_->level},
                     {"eyePhase", detection_->eyePhase}};
    }
    return {{"settings", settings_},
            {"timer", {{"phase", phaseName(timer_.phase)}, {"remainingSeconds", remaining},
                       {"totalSeconds", timer_.duration}, {"round", timer_.round},
                       {"learningSeconds", block.is_null() ? Json(nullptr) : block.at("learningSeconds")}}},
            {"device", {{"connected", connected}, {"face", std::move(face)},
                        {"tracking", companionTracking_}, {"detection", std::move(detection)}}},
            {"voice", {{"cue", cue_ ? Json(voiceCueName(*cue_)) : Json(nullptr)},
                       {"sequence", voiceSequence_}, {"localPlayback", voicePlayback_.enabled()},
                       {"question", voiceQuestionStatus_ ? Json(*voiceQuestionStatus_) : Json(nullptr)}}},
            {"stats", statistics(now)}};
}

Json Dashboard::state(Seconds now) {
    std::lock_guard lock(mutex_);
    advance(now);
    updateVoice(now, false);
    maybePersist(now);
    return stateLocked(now);
}

Json Dashboard::setSettings(const Json& patch, Seconds now) {
    std::lock_guard lock(mutex_);
    auto next = mergedSettings(settings_, patch);
    advance(now);
    settings_ = std::move(next);
    if (!settings_.at("active").get<bool>() || settings_.at("silentMode").get<bool>()) {
        voicePlayback_.cancelQuestion();
    }
    updateVoice(now, false);
    dirty_ = true;
    persist(now);
    return stateLocked(now);
}

bool Dashboard::beginVoiceQuestion() {
    std::lock_guard lock(mutex_);
    if (!settings_.at("active").get<bool>() || settings_.at("silentMode").get<bool>() ||
        !voicePlayback_.beginQuestion()) {
        return false;
    }
    voiceQuestionStatus_ = "listening";
    return true;
}

bool Dashboard::voiceQuestionAllowed() {
    return voicePlayback_.questionAllowed();
}

void Dashboard::cancelVoiceQuestion() {
    voicePlayback_.cancelQuestion();
}

void Dashboard::speakVoiceAnswer(const std::vector<std::uint8_t>& pcm) {
    setVoiceQuestionStatus("speaking");
    voicePlayback_.speakAnswer(pcm);
}

void Dashboard::endVoiceQuestion(bool failed) {
    std::lock_guard lock(mutex_);
    voicePlayback_.endQuestion();
    voiceQuestionStatus_ = failed ? "error" : "ready";
}

void Dashboard::setVoiceQuestionStatus(const char* status) {
    std::lock_guard lock(mutex_);
    voiceQuestionStatus_ = status;
}

Json Dashboard::timerCommand(const Json& command, Seconds now) {
    if (!command.is_object() || command.size() != 1 || !command.contains("action") ||
        !command.at("action").is_string()) {
        throw std::invalid_argument("A timer command needs one action.");
    }
    const auto action = command.at("action").get<std::string>();
    std::lock_guard lock(mutex_);
    advance(now);
    if (action == "start") {
        if (timer_.phase != Phase::idle) throw Conflict("A focus cycle is already running.");
        resetVoice();
        timer_.cycle = settings_;
        timer_.phase = Phase::focus;
        timer_.started = timer_.accounted = now;
        timer_.duration = settings_.at("focusMinutes").get<int>() * 60;
        timer_.round = 1;
        startMeasuredBlock();
    } else if (action == "stop") {
        closeMeasuredBlock(now);
        timer_ = {};
        resetVoice();
    } else if (action == "skip") {
        if (timer_.phase == Phase::idle) throw Conflict("Start a focus cycle first.");
        transition(std::max(timer_.accounted, now));
    } else {
        throw std::invalid_argument("Action must be start, stop, or skip.");
    }
    dirty_ = true;
    persist(now);
    return stateLocked(now);
}

Json Dashboard::observe(const Json& observation, Seconds now) {
    auto face = readFace(observation);
    std::optional<bool> productive;
    if (observation.contains("productive")) {
        if (!observation.at("productive").is_boolean()) {
            throw std::invalid_argument("productive must be true or false.");
        }
        productive = observation.at("productive").get<bool>();
    }
    std::optional<Seconds> distractionSeconds;
    if (observation.contains("distractionSeconds")) {
        const auto& duration = observation.at("distractionSeconds");
        if (productive != false || !duration.is_number_integer() || duration < 0 ||
            duration > maxReportedDistraction) {
            throw std::invalid_argument("distractionSeconds must be an integer from 0 to 86400 with productive false.");
        }
        distractionSeconds = duration.get<Seconds>();
    }
    std::lock_guard lock(mutex_);
    advance(now);
    updateVoice(now, false);
    observation_ = Observation{now, std::move(face), productive};
    detection_.reset();
    if (timer_.phase == Phase::focus && productive == false) {
        if (!distraction_ || distractionSeconds) {
            const auto started = now - distractionSeconds.value_or(distractionTolerance);
            if (distraction_) distraction_->started = started;
            else distraction_ = Distraction{started};
        }
    }
    updateVoice(now, true);
    maybePersist(now);
    return stateLocked(now);
}

Json Dashboard::reportCompanion(const Json& report, Seconds now) {
    if (!report.is_object() || report.size() != (report.contains("eyePhase") ? 8 : 7) ||
        !report.contains("x") || !report.contains("y") ||
        !report.contains("present") || !report.contains("reason") || !report.contains("interruptionSeconds") ||
        !report.contains("escalationLevel") || !report.contains("learning")) {
        throw std::invalid_argument("Expected the Companion detection and learning report.");
    }
    auto face = readFace({{"x", report.at("x")}, {"y", report.at("y")}});
    const auto& present = report.at("present");
    const auto& reason = report.at("reason");
    const auto& interruption = report.at("interruptionSeconds");
    const auto& level = report.at("escalationLevel");
    const auto eyePhase = report.value("eyePhase", Json(nullptr));
    if ((!present.is_null() && !present.is_boolean()) ||
        (!reason.is_null() && reason != "absent" && reason != "head_turned" && reason != "phone" &&
         reason != "eyes_closed" && reason != "gaze_away") ||
        !interruption.is_number_integer() || interruption < 0 || interruption > maxReportedDistraction ||
        !level.is_number_integer() || level < 0 || level > 3 ||
        (!eyePhase.is_null() && eyePhase != "chill" && eyePhase != "attentive" && eyePhase != "angry")) {
        throw std::invalid_argument("Invalid Companion detection values.");
    }

    const auto& learning = report.at("learning");
    if (!learning.is_null() &&
        (!learning.is_object() || learning.size() != 3 || !learning.contains("id") ||
         !learning.contains("seconds") || !learning.contains("observedAt") ||
         !learning.at("id").is_number_integer() || learning.at("id") < 1 ||
         !learning.at("seconds").is_number_integer() || learning.at("seconds") < 0 ||
         !learning.at("observedAt").is_number_integer() || learning.at("observedAt") < 0 ||
         learning.at("observedAt") >= (now + 1) * 1000)) {
        throw std::invalid_argument("Invalid Companion learning values.");
    }

    std::lock_guard lock(mutex_);
    advance(now);
    updateVoice(now, false);
    bool current = false;
    if (companionTracking_ && !learning.is_null()) {
        const auto id = learning.at("id").get<Seconds>();
        const auto block = measuredBlocks_.find(std::to_string(id));
        if (block != measuredBlocks_.end()) {
            const auto started = block->at("start").get<Seconds>();
            const auto ended = block->at("end").get<Seconds>();
            const auto sampled = learning.at("observedAt").get<Seconds>();
            const auto seconds = learning.at("seconds").get<Seconds>();
            if (sampled >= started * 1000 && sampled <= ended * 1000 &&
                seconds >= 0 && seconds <= sampled / 1000 - started &&
                sampled >= block->at("observedAt").get<Seconds>()) {
                if (sampled > block->at("observedAt").get<Seconds>()) {
                    // The detector may retroactively deduct a distraction.
                    (*block)["seconds"] = seconds;
                    (*block)["observedAt"] = sampled;
                    dirty_ = true;
                }
                current = id == timer_.blockId;
            }
        }
    }

    const bool live = current || (timer_.phase == Phase::idle && learning.is_null() && !eyePhase.is_null());
    const auto shownPhase = timer_.phase == Phase::rest || timer_.phase == Phase::longRest
        ? Json("chill") : eyePhase;
    detection_ = Detection{present, live ? reason : Json(nullptr),
                           live ? interruption.get<Seconds>() : 0, live ? level.get<int>() : 0, shownPhase};
    const bool distracted = current && !reason.is_null();
    observation_ = Observation{now, std::move(face), !distracted};
    if (distracted) {
        const auto started = now - detection_->interruption;
        if (distraction_) distraction_->started = started;
        else distraction_ = Distraction{started};
    }
    updateVoice(now, true);
    maybePersist(now);
    return {{"tracking", companionTracking_}, {"active", settings_.at("active")}, {"block", activeBlock()}};
}

} // namespace clio
