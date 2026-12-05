#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace clio {

class PushToTalkInput {
public:
    PushToTalkInput(std::string gpioChip, unsigned int pin, std::string microphone);
    ~PushToTalkInput();

    PushToTalkInput(const PushToTalkInput&) = delete;
    PushToTalkInput& operator=(const PushToTalkInput&) = delete;

    // Call these sequentially from one worker. A stable release must arm
    // each wait before a fresh press can start a recording.
    bool waitForPress(const std::function<bool()>& running);

    // Uses one accepted press. Stops the microphone at release or 15 seconds
    // and only returns accepted audio after release. Returns raw PCM16LE at
    // 24 kHz, mono, or empty on cancellation or less than 250 ms of audio.
    std::vector<std::uint8_t> record(const std::function<bool()>& allowed);

private:
    struct Impl;
    std::unique_ptr<Impl> input_;
};

} // namespace clio
