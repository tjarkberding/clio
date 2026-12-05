#include "voice_playback.hpp"

#include <utility>

#ifdef __linux__
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <system_error>

#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;
#endif

namespace clio {

const char* voiceCueName(VoiceCue cue) noexcept {
    return cue == VoiceCue::refocus ? "refocus" : "return-to-desk";
}

VoicePlayback::VoicePlayback(std::filesystem::path audioDirectory, std::optional<std::string> device)
#ifdef __linux__
    : audioDirectory_(std::move(audioDirectory)), device_(std::move(device))
#endif
{
#ifdef __linux__
    if (device_) watcher_ = std::thread(&VoicePlayback::watchPlayer, this);
#else
    (void)audioDirectory;
    (void)device;
#endif
}

VoicePlayback::~VoicePlayback() {
#ifdef __linux__
    if (!watcher_.joinable()) return;
    {
        std::lock_guard lock(mutex_);
        reapLocked();
        closing_ = true;
        if (player_ != 0) kill(player_, SIGKILL);
    }
    changed_.notify_all();
    watcher_.join();
#endif
}

bool VoicePlayback::enabled() const noexcept {
#ifdef __linux__
    return device_.has_value();
#else
    return false;
#endif
}

void VoicePlayback::play(VoiceCue cue) {
#ifdef __linux__
    if (!device_) return;
    std::lock_guard lock(mutex_);
    reapLocked();
    if (player_ == 0 && !question_) {
        playFileLocked(audioDirectory_ / (std::string(voiceCueName(cue)) + ".wav"));
    }
#else
    (void)cue;
#endif
}

void VoicePlayback::stopReminder() {
#ifdef __linux__
    std::lock_guard lock(mutex_);
    if (!question_) stopLocked();
#endif
}

bool VoicePlayback::beginQuestion() {
#ifdef __linux__
    if (!device_) return false;
    std::unique_lock lock(mutex_);
    if (question_) return false;
    question_ = true;
    cancelled_ = false;
    stopLocked();
    if (changed_.wait_for(lock, std::chrono::milliseconds(250), [this] { return player_ == 0; })) {
        return true;
    }
    question_ = false;
#endif
    return false;
}

bool VoicePlayback::questionAllowed() {
#ifdef __linux__
    std::lock_guard lock(mutex_);
    return question_ && !cancelled_;
#else
    return false;
#endif
}

void VoicePlayback::speakAnswer(const std::vector<std::uint8_t>& pcm) {
#ifdef __linux__
    if (pcm.empty()) return;
    // aplay reads the generated WAV from stdin after the bundled meow.
    // tmpfile is anonymous and automatically closes with this turn.
    const auto closeFile = [](std::FILE* file) { std::fclose(file); };
    std::unique_ptr<std::FILE, decltype(closeFile)> wave(std::tmpfile(), closeFile);
    if (!wave) throw std::runtime_error("Could not buffer Clio's answer for playback.");
    constexpr std::uint32_t sampleRate = 24000;
    const auto size = static_cast<std::uint32_t>(pcm.size());
    const auto write = [&wave](const void* data, std::size_t count) {
        if (std::fwrite(data, 1, count, wave.get()) != count) {
            throw std::runtime_error("Could not buffer Clio's answer for playback.");
        }
    };
    const auto littleEndian = [&write](std::uint32_t value, std::size_t bytes) {
        const std::uint8_t data[] = {static_cast<std::uint8_t>(value),
                                     static_cast<std::uint8_t>(value >> 8),
                                     static_cast<std::uint8_t>(value >> 16),
                                     static_cast<std::uint8_t>(value >> 24)};
        write(data, bytes);
    };
    write("RIFF", 4);
    littleEndian(36 + size, 4);
    write("WAVEfmt ", 8);
    littleEndian(16, 4);
    littleEndian(1, 2); // PCM
    littleEndian(1, 2); // Mono
    littleEndian(sampleRate, 4);
    littleEndian(sampleRate * 2, 4);
    littleEndian(2, 2);
    littleEndian(16, 2);
    write("data", 4);
    littleEndian(size, 4);
    write(pcm.data(), pcm.size());
    if (std::fflush(wave.get()) != 0 || std::fseek(wave.get(), 0, SEEK_SET) != 0) {
        throw std::runtime_error("Could not prepare Clio's answer for playback.");
    }

    std::unique_lock lock(mutex_);
    if (!question_ || cancelled_) return;
    if (!playFileLocked(audioDirectory_ / "meow.wav", fileno(wave.get()))) {
        throw std::runtime_error("Could not start Clio's answer playback.");
    }
    if (!changed_.wait_for(lock, std::chrono::seconds(40), [this] { return player_ == 0; })) {
        kill(player_, SIGKILL);
        throw std::runtime_error("Clio's answer playback timed out.");
    }
    if (!cancelled_ && !playedSuccessfully_) {
        throw std::runtime_error("The speaker could not play Clio's answer.");
    }
#else
    (void)pcm;
#endif
}

void VoicePlayback::cancelQuestion() {
#ifdef __linux__
    std::lock_guard lock(mutex_);
    if (!question_) return;
    cancelled_ = true;
    stopLocked();
#endif
}

void VoicePlayback::endQuestion() {
#ifdef __linux__
    std::lock_guard lock(mutex_);
    question_ = false;
#endif
}

#ifdef __linux__
bool VoicePlayback::playFileLocked(const std::filesystem::path& file, int answerFd) {
    std::error_code fileError;
    if (!std::filesystem::is_regular_file(file, fileError)) {
        std::cerr << "Clio voice clip is unavailable: " << file << '\n';
        return false;
    }
    std::string executable = "aplay";
    std::string quiet = "-q";
    std::string selectDevice = "-D";
    std::string endOptions = "--";
    std::string fileName = file.string();
    std::string standardInput = "-";
    char* arguments[] = {executable.data(), quiet.data(), selectDevice.data(),
                         device_->data(), endOptions.data(), fileName.data(),
                         answerFd >= 0 ? standardInput.data() : nullptr, nullptr};
    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_t* playbackActions = nullptr;
    int error = 0;
    if (answerFd >= 0) {
        error = posix_spawn_file_actions_init(&actions);
        if (error == 0) {
            playbackActions = &actions;
            error = posix_spawn_file_actions_adddup2(playbackActions, answerFd, STDIN_FILENO);
        }
    }
    pid_t pid;
    if (error == 0) {
        error = posix_spawnp(&pid, executable.c_str(), playbackActions, nullptr, arguments, environ);
    }
    if (playbackActions) posix_spawn_file_actions_destroy(playbackActions);
    if (error != 0) {
        std::cerr << "Clio could not start aplay: " << std::generic_category().message(error) << '\n';
        return false;
    }
    player_ = pid;
    playedSuccessfully_ = false;
    changed_.notify_all();
    return true;
}

void VoicePlayback::stopLocked() {
    if (!device_) return;
    reapLocked();
    if (player_ != 0 && !stopping_) {
        kill(player_, SIGTERM);
        stopping_ = true;
    }
}

void VoicePlayback::reapLocked() {
    if (player_ == 0) return;
    pid_t result;
    int status = 0;
    do {
        result = waitpid(player_, &status, WNOHANG);
    } while (result == -1 && errno == EINTR);
    if (result != 0) {
        playedSuccessfully_ = result > 0 && WIFEXITED(status) && WEXITSTATUS(status) == 0;
        player_ = 0;
        stopping_ = false;
        changed_.notify_all();
    }
}

void VoicePlayback::watchPlayer() {
    std::unique_lock lock(mutex_);
    while (!closing_) {
        changed_.wait(lock, [this] { return closing_ || player_ != 0; });
        if (closing_) break;
        reapLocked();
        if (player_ != 0) changed_.wait_for(lock, std::chrono::milliseconds(100));
    }
    const auto remaining = player_;
    lock.unlock();
    if (remaining != 0) {
        while (waitpid(remaining, nullptr, 0) == -1 && errno == EINTR) {}
    }
}
#endif

} // namespace clio
