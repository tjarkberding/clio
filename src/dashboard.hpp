#pragma once

#include "voice_playback.hpp"

#include <cstdint>
#include <filesystem>
#include <mutex>
#include <optional>
#include <stdexcept>

#include <nlohmann/json.hpp>

namespace clio {

using Json = nlohmann::json;
using Seconds = std::int64_t;

class Conflict : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

class Dashboard {
public:
    Dashboard(std::filesystem::path dataDirectory, bool demo,
              std::filesystem::path audioDirectory = {},
              std::optional<std::string> playbackDevice = std::nullopt);

    Json state(Seconds now);
    Json setSettings(const Json& patch, Seconds now);
    Json timerCommand(const Json& command, Seconds now);
    Json observe(const Json& observation, Seconds now);
    bool beginVoiceQuestion();
    bool voiceQuestionAllowed();
    void cancelVoiceQuestion();
    void speakVoiceAnswer(const std::vector<std::uint8_t>& pcm);
    void endVoiceQuestion(bool failed);
    void setVoiceQuestionStatus(const char* status);

private:
    enum class Phase { idle, focus, rest, longRest };

    struct Timer {
        Phase phase = Phase::idle;
        Seconds started = 0;
        Seconds accounted = 0;
        Seconds duration = 0;
        int round = 0;
        bool counted = false;
        Json cycle = Json::object();
    };

    struct Observation {
        Seconds time;
        Json face;
        std::optional<bool> productive;
    };

    struct Distraction {
        Seconds started;
        bool handled = false;
    };

    static const char* phaseName(Phase phase);
    void load();
    void persist(Seconds now);
    void maybePersist(Seconds now);
    void advance(Seconds now);
    void transition(Seconds now);
    void creditFocus(Seconds from, Seconds until);
    void resetVoice();
    void updateVoice(Seconds now, bool newObservation);
    Json stateLocked(Seconds now) const;
    Json statistics(Seconds now) const;

    std::mutex mutex_;
    std::filesystem::path file_;
    bool demo_;
    Json settings_;
    Json days_ = Json::object();
    Timer timer_;
    std::optional<Observation> observation_;
    std::optional<Distraction> distraction_;
    std::optional<VoiceCue> cue_;
    std::uint64_t voiceSequence_ = 0;
    std::optional<std::string> voiceQuestionStatus_;
    VoicePlayback voicePlayback_;
    bool dirty_ = false;
    Seconds lastSaved_ = 0;
};

} // namespace clio
