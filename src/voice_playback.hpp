#pragma once

#include <condition_variable>
#include <cstdint>
#include <filesystem>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

namespace clio {

enum class VoiceCue { refocus, returnToDesk };

const char* voiceCueName(VoiceCue cue) noexcept;

class VoicePlayback {
public:
    VoicePlayback(std::filesystem::path audioDirectory, std::optional<std::string> device);
    ~VoicePlayback();

    bool enabled() const noexcept;
    void play(VoiceCue cue);
    void stopReminder();
    bool beginQuestion();
    bool questionAllowed();
    void speakAnswer(const std::vector<std::uint8_t>& pcm);
    void cancelQuestion();
    void endQuestion();

private:
#ifdef __linux__
    void reapLocked();
    void stopLocked();
    bool playFileLocked(const std::filesystem::path& file, int answerFd = -1);
    void watchPlayer();

    std::filesystem::path audioDirectory_;
    std::optional<std::string> device_;
    std::mutex mutex_;
    std::condition_variable changed_;
    int player_ = 0;
    bool stopping_ = false;
    bool closing_ = false;
    bool question_ = false;
    bool cancelled_ = false;
    bool playedSuccessfully_ = false;
    std::thread watcher_;
#endif
};

} // namespace clio
