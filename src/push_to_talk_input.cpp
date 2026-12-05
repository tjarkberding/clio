#include "push_to_talk_input.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <stdexcept>
#include <system_error>
#include <thread>
#include <utility>

#include <fcntl.h>
#include <gpiod.h>
#include <poll.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;

namespace clio {
namespace {

using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

constexpr auto debounce = 30ms;
constexpr auto pollInterval = 10ms;
constexpr auto captureLimit = 15s;
constexpr auto eventCapacity = 16;
constexpr std::size_t sampleRate = 24000;
constexpr std::size_t sampleBytes = 2;
constexpr auto minimumBytes = sampleRate * sampleBytes / 4;
constexpr auto maximumBytes = sampleRate * sampleBytes * captureLimit.count();

[[noreturn]] void fail(const char* operation) {
    throw std::system_error(errno, std::generic_category(), operation);
}

class CapturePipe {
public:
    CapturePipe() {
        if (pipe2(fds_, O_CLOEXEC) < 0) fail("Open push-to-talk audio pipe");
        if (fcntl(fds_[0], F_SETFL, O_NONBLOCK) < 0) {
            const auto error = errno;
            close(fds_[0]);
            close(fds_[1]);
            throw std::system_error(error, std::generic_category(), "Set nonblocking audio pipe");
        }
    }

    ~CapturePipe() {
        closeWrite();
        close(fds_[0]);
    }

    CapturePipe(const CapturePipe&) = delete;
    CapturePipe& operator=(const CapturePipe&) = delete;

    int readFd() const { return fds_[0]; }
    int writeFd() const { return fds_[1]; }

    void closeWrite() {
        if (fds_[1] >= 0) close(std::exchange(fds_[1], -1));
    }

private:
    int fds_[2] = {-1, -1};
};

class Recorder {
public:
    explicit Recorder(const std::string& microphone) {
        std::array<std::string, 9> arguments{
            "arecord", "--quiet", "--device=" + microphone, "--file-type=raw",
            "--format=S16_LE", "--rate=" + std::to_string(sampleRate), "--channels=1",
            "--duration=" + std::to_string(captureLimit.count()), "--period-time=20000"
        };
        std::array<char*, arguments.size() + 1> argv{};
        for (std::size_t i = 0; i < arguments.size(); ++i) argv[i] = arguments[i].data();

        posix_spawn_file_actions_t actions;
        auto result = posix_spawn_file_actions_init(&actions);
        if (result) throw std::system_error(result, std::generic_category(), "Set up arecord");

        result = posix_spawn_file_actions_addclose(&actions, pipe_.readFd());
        if (!result) result = posix_spawn_file_actions_adddup2(&actions, pipe_.writeFd(), STDOUT_FILENO);
        if (!result && pipe_.writeFd() != STDOUT_FILENO) {
            result = posix_spawn_file_actions_addclose(&actions, pipe_.writeFd());
        }
        if (!result) result = posix_spawnp(&pid_, argv[0], &actions, nullptr, argv.data(), environ);
        posix_spawn_file_actions_destroy(&actions);
        pipe_.closeWrite();
        if (result) throw std::system_error(result, std::generic_category(), "Start arecord");
    }

    ~Recorder() {
        if (finished()) return;
        kill(pid_, SIGTERM);
        const auto deadline = Clock::now() + 100ms;
        while (Clock::now() < deadline) {
            if (finished()) return;
            std::this_thread::sleep_for(5ms);
        }
        kill(pid_, SIGKILL);
        while (waitpid(pid_, nullptr, 0) < 0 && errno == EINTR) {}
    }

    Recorder(const Recorder&) = delete;
    Recorder& operator=(const Recorder&) = delete;

    int outputFd() const { return pipe_.readFd(); }

private:
    bool finished() const {
        pid_t status;
        do {
            status = waitpid(pid_, nullptr, WNOHANG);
        } while (status < 0 && errno == EINTR);
        return status != 0;
    }

    CapturePipe pipe_;
    pid_t pid_ = -1;
};

} // namespace

struct PushToTalkInput::Impl {
    struct Edges {
        bool changed = false;
        bool released = false;
    };

    Impl(const std::string& chipPath, unsigned int offset, std::string device)
        : pin(offset), microphone(std::move(device)) {
        if (chipPath.empty() || microphone.empty()) {
            throw std::invalid_argument("Push-to-talk requires a GPIO chip and an ALSA microphone");
        }

        chip.reset(gpiod_chip_open(chipPath.c_str()));
        if (!chip) fail("Open push-to-talk GPIO chip");

        std::unique_ptr<gpiod_line_settings, decltype(&gpiod_line_settings_free)> settings(
            gpiod_line_settings_new(), gpiod_line_settings_free);
        std::unique_ptr<gpiod_line_config, decltype(&gpiod_line_config_free)> lines(
            gpiod_line_config_new(), gpiod_line_config_free);
        std::unique_ptr<gpiod_request_config, decltype(&gpiod_request_config_free)> consumer(
            gpiod_request_config_new(), gpiod_request_config_free);
        if (!settings || !lines || !consumer) fail("Allocate push-to-talk GPIO configuration");

        if (gpiod_line_settings_set_direction(settings.get(), GPIOD_LINE_DIRECTION_INPUT) < 0 ||
            gpiod_line_settings_set_bias(settings.get(), GPIOD_LINE_BIAS_PULL_UP) < 0 ||
            gpiod_line_settings_set_edge_detection(settings.get(), GPIOD_LINE_EDGE_BOTH) < 0) {
            fail("Configure push-to-talk GPIO as a pull-up input");
        }
        gpiod_line_settings_set_active_low(settings.get(), true);
        if (gpiod_line_config_add_line_settings(lines.get(), &pin, 1, settings.get()) < 0) {
            fail("Set push-to-talk GPIO line settings");
        }
        gpiod_request_config_set_consumer(consumer.get(), "clio-push-to-talk");
        request.reset(gpiod_chip_request_lines(chip.get(), consumer.get(), lines.get()));
        if (!request) fail("Request push-to-talk GPIO line");

        events.reset(gpiod_edge_event_buffer_new(eventCapacity));
        if (!events) fail("Allocate push-to-talk GPIO event buffer");
    }

    bool pressed() const {
        const auto value = gpiod_line_request_get_value(request.get(), pin);
        if (value == GPIOD_LINE_VALUE_ERROR) fail("Read push-to-talk button");
        return value == GPIOD_LINE_VALUE_ACTIVE;
    }

    Edges readEdges(std::chrono::nanoseconds timeout) const {
        const auto ready = gpiod_line_request_wait_edge_events(request.get(), timeout.count());
        if (ready <= 0) {
            if (ready < 0 && errno != EINTR) fail("Wait for push-to-talk GPIO event");
            return {};
        }
        const auto count = gpiod_line_request_read_edge_events(request.get(), events.get(), eventCapacity);
        if (count < 0) {
            if (errno != EINTR) fail("Read push-to-talk GPIO event");
            return {};
        }
        for (int i = 0; i < count; ++i) {
            const auto edge = gpiod_edge_event_buffer_get_event(events.get(), i);
            if (gpiod_edge_event_get_event_type(edge) == GPIOD_EDGE_EVENT_FALLING_EDGE) {
                return {true, true};
            }
        }
        return {count > 0, false};
    }

    bool waitForRelease(const std::function<bool()>& allowed) const {
        auto stableSince = Clock::now();
        while (allowed()) {
            const auto edge = readEdges(0ns);
            const auto held = pressed();
            const auto now = Clock::now();
            if (edge.changed || held) stableSince = now;
            if (!held && now - stableSince >= debounce) return allowed();
            if (readEdges(pollInterval).changed) stableSince = Clock::now();
        }
        return false;
    }

    std::vector<std::uint8_t> capture(const std::function<bool()>& allowed) const;

    unsigned int pin;
    std::string microphone;
    bool pressReady = false;
    std::unique_ptr<gpiod_chip, decltype(&gpiod_chip_close)> chip{nullptr, gpiod_chip_close};
    std::unique_ptr<gpiod_line_request, decltype(&gpiod_line_request_release)> request{nullptr, gpiod_line_request_release};
    std::unique_ptr<gpiod_edge_event_buffer, decltype(&gpiod_edge_event_buffer_free)> events{
        nullptr, gpiod_edge_event_buffer_free};
};

PushToTalkInput::PushToTalkInput(std::string gpioChip, unsigned int pin, std::string microphone)
    : input_(std::make_unique<Impl>(gpioChip, pin, std::move(microphone))) {}

PushToTalkInput::~PushToTalkInput() = default;

bool PushToTalkInput::waitForPress(const std::function<bool()>& running) {
    input_->pressReady = false;
    bool armed = false;
    auto held = input_->pressed();
    auto stableSince = Clock::now();
    while (running()) {
        const auto down = input_->pressed();
        const auto now = Clock::now();
        if (down != held) {
            held = down;
            stableSince = now;
        }
        if (now - stableSince >= debounce) {
            if (!held) armed = true;
            else if (armed) {
                input_->pressReady = true;
                return true;
            }
        }
        if (input_->readEdges(pollInterval).changed) stableSince = Clock::now();
    }
    return false;
}

std::vector<std::uint8_t> PushToTalkInput::Impl::capture(const std::function<bool()>& allowed) const {
    Recorder recorder(microphone);
    const auto deadline = Clock::now() + captureLimit;
    std::vector<std::uint8_t> pcm;
    std::array<std::uint8_t, 4096> chunk{};
    pollfd fds[] = {
        {gpiod_line_request_get_fd(request.get()), POLLIN, 0},
        {recorder.outputFd(), POLLIN, 0}
    };
    while (Clock::now() < deadline && pcm.size() < maximumBytes) {
        if (!allowed()) return {};
        if (readEdges(0ns).released || !pressed()) break;

        if (poll(fds, 2, static_cast<int>(pollInterval.count())) < 0) {
            if (errno == EINTR) continue;
            fail("Wait for push-to-talk input");
        }
        if (fds[0].revents & (POLLERR | POLLHUP | POLLNVAL)) {
            throw std::runtime_error("Push-to-talk GPIO disconnected");
        }
        if (!allowed()) return {};
        // The first inactive edge stops capture. A fresh, debounced press
        // is required to start it again, including after a contact bounce.
        if (readEdges(0ns).released || !pressed()) break;
        if (Clock::now() >= deadline) break;
        if (!(fds[1].revents & (POLLIN | POLLHUP | POLLERR | POLLNVAL))) continue;

        const auto amount = std::min(chunk.size(), maximumBytes - pcm.size());
        const auto bytesRead = read(recorder.outputFd(), chunk.data(), amount);
        if (bytesRead < 0) {
            if (errno == EAGAIN || errno == EINTR) continue;
            fail("Read push-to-talk audio");
        }
        if (bytesRead == 0) {
            throw std::runtime_error("arecord closed the microphone before the capture completed");
        }
        pcm.insert(pcm.end(), chunk.begin(), chunk.begin() + bytesRead);
    }

    if (!allowed() || pcm.size() < minimumBytes) return {};
    pcm.resize(pcm.size() - pcm.size() % sampleBytes);
    return pcm;
}

std::vector<std::uint8_t> PushToTalkInput::record(const std::function<bool()>& allowed) {
    if (!std::exchange(input_->pressReady, false) || !allowed() ||
        input_->readEdges(0ns).released || !input_->pressed()) return {};

    auto pcm = input_->capture(allowed);
    // Even when the limit ends capture, release remains the confirmation to
    // send. Keeping this wait outside capture closes the microphone first.
    if (pcm.empty() || !input_->waitForRelease(allowed)) return {};
    return pcm;
}

} // namespace clio
