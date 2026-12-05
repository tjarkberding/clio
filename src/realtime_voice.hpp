#pragma once

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace clio {

struct VoiceAnswer {
    std::vector<std::uint8_t> pcm;
    std::string questionText;
    std::string answerText;
};

// The PCM input and output are signed 16-bit little-endian mono at 24 kHz.
VoiceAnswer requestVoiceAnswer(const std::string& apiKey, const std::string& voice,
                               const std::vector<std::uint8_t>& question,
                               const std::string& instructions,
                               const std::function<bool()>& allowed);

} // namespace clio
