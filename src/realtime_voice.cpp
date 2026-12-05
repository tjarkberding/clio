#include "realtime_voice.hpp"

#include <curl/curl.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string_view>
#include <thread>

namespace clio {
namespace {

using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

constexpr char SecretUrl[] = "https://api.elevenlabs.io/v1/convai/realtime/client_secrets";
constexpr char RealtimeUrl[] = "wss://api.elevenlabs.io/v1/convai/realtime";
constexpr std::size_t PcmBytesPerSecond = 24000 * 2;
constexpr std::size_t MaxQuestion = 20 * PcmBytesPerSecond;
constexpr std::size_t MaxAnswer = 20 * PcmBytesPerSecond;
constexpr std::size_t MaxEvent = 256 * 1024;
constexpr char Base64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

struct RequestGuard {
    const std::function<bool()>& allowed;
    const Clock::time_point deadline = Clock::now() + 30s;

    bool permitted() const noexcept {
        try {
            return allowed();
        } catch (...) {
            return false;
        }
    }

    void check() const {
        if (!permitted()) throw std::runtime_error("Voice request cancelled");
        if (Clock::now() >= deadline) throw std::runtime_error("Voice request timed out");
    }
};

int cancelTransfer(void* userdata, curl_off_t, curl_off_t, curl_off_t, curl_off_t) noexcept {
    const auto& guard = *static_cast<const RequestGuard*>(userdata);
    return !guard.permitted() || Clock::now() >= guard.deadline;
}

class CurlGlobal {
public:
    CurlGlobal() {
        if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) {
            throw std::runtime_error("Could not initialize voice transport");
        }
    }

    ~CurlGlobal() { curl_global_cleanup(); }
};

using CurlHandle = std::unique_ptr<CURL, decltype(&curl_easy_cleanup)>;
using HeaderList = std::unique_ptr<curl_slist, decltype(&curl_slist_free_all)>;

template <typename T>
void setOption(CURL* curl, CURLoption option, T value) {
    if (curl_easy_setopt(curl, option, value) != CURLE_OK) {
        throw std::runtime_error("Could not configure voice transport");
    }
}

void addHeader(HeaderList& headers, const std::string& value) {
    auto* next = curl_slist_append(headers.get(), value.c_str());
    if (!next) throw std::runtime_error("Could not configure voice headers");
    headers.release();
    headers.reset(next);
}

CurlHandle openTransfer(const char* url, const char* protocol, const RequestGuard& guard) {
    static const CurlGlobal runtime;
    CurlHandle curl(curl_easy_init(), curl_easy_cleanup);
    if (!curl) throw std::runtime_error("Could not initialize voice request");
    guard.check();
    const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
        guard.deadline - Clock::now());
    setOption(curl.get(), CURLOPT_URL, url);
    setOption(curl.get(), CURLOPT_PROTOCOLS_STR, protocol);
    setOption(curl.get(), CURLOPT_SSL_VERIFYPEER, 1L);
    setOption(curl.get(), CURLOPT_SSL_VERIFYHOST, 2L);
    setOption(curl.get(), CURLOPT_FOLLOWLOCATION, 0L);
    setOption(curl.get(), CURLOPT_CONNECTTIMEOUT_MS, 6000L);
    setOption(curl.get(), CURLOPT_TIMEOUT_MS, std::max(1L, static_cast<long>(remaining.count())));
    setOption(curl.get(), CURLOPT_NOSIGNAL, 1L);
    setOption(curl.get(), CURLOPT_NOPROGRESS, 0L);
    setOption(curl.get(), CURLOPT_XFERINFOFUNCTION, cancelTransfer);
    setOption(curl.get(), CURLOPT_XFERINFODATA, &guard);
    return curl;
}

std::size_t acceptSecretBody(char* data, std::size_t size, std::size_t count,
                             void* userdata) noexcept {
    constexpr std::size_t MaxSecretBody = 32 * 1024;
    auto& body = *static_cast<std::string*>(userdata);
    if (count && size > (MaxSecretBody - body.size()) / count) return 0;
    try {
        body.append(data, size * count);
        return size * count;
    } catch (...) {
        return 0;
    }
}

bool headerToken(std::string_view value) {
    constexpr std::string_view Symbols = "!#$%&'*+-.^_`|~";
    return !value.empty() && value.size() <= 8192 &&
           std::all_of(value.begin(), value.end(), [Symbols](unsigned char ch) {
               return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
                      (ch >= '0' && ch <= '9') || Symbols.find(ch) != std::string_view::npos;
           });
}

const std::string* stringField(const Json& value, const char* name) {
    const auto found = value.find(name);
    if (found == value.end()) return nullptr;
    return found->get_ptr<const std::string*>();
}

std::string ephemeralSecret(const std::string& apiKey, const std::string& voice,
                            const std::string& instructions, const RequestGuard& guard) {
    const Json payload = {
        {"expires_after", {{"anchor", "created_at"}, {"seconds", 60}}},
        {"session", {
            {"type", "realtime"},
            {"model", "eleven_realtime_v1_mini"},
            {"instructions", instructions},
            {"output_modalities", Json::array({"audio"})},
            {"max_duration_seconds", 60},
            {"audio", {
                {"input", {
                    {"format", {{"type", "audio/pcm"}, {"rate", 24000}}},
                    {"turn_detection", nullptr},
                    {"pacing", "bursty"},
                    {"transcription", Json::object()}
                }},
                {"output", {
                    {"format", {{"type", "audio/pcm"}}},
                    {"voice", voice.empty() ? "brian" : voice}
                }}
            }}
        }}
    };
    auto post = payload.dump(-1, ' ', false, Json::error_handler_t::replace);
    std::string body;
    HeaderList headers(nullptr, curl_slist_free_all);
    addHeader(headers, "Content-Type: application/json");
    addHeader(headers, "xi-api-key: " + apiKey);
    auto curl = openTransfer(SecretUrl, "https", guard);
    setOption(curl.get(), CURLOPT_HTTPHEADER, headers.get());
    setOption(curl.get(), CURLOPT_POSTFIELDS, post.c_str());
    setOption(curl.get(), CURLOPT_POSTFIELDSIZE, static_cast<long>(post.size()));
    setOption(curl.get(), CURLOPT_WRITEFUNCTION, acceptSecretBody);
    setOption(curl.get(), CURLOPT_WRITEDATA, &body);

    const auto result = curl_easy_perform(curl.get());
    guard.check();
    long status = 0;
    curl_easy_getinfo(curl.get(), CURLINFO_RESPONSE_CODE, &status);
    if (status == 401 || status == 403) throw std::runtime_error("ElevenLabs rejected the API credentials");
    if (status == 429) throw std::runtime_error("ElevenLabs voice usage limit reached");
    if (result != CURLE_OK || status < 200 || status >= 300) {
        throw std::runtime_error("Could not start an ElevenLabs voice session");
    }

    const auto secret = Json::parse(body, nullptr, false);
    const auto* token = stringField(secret, "value");
    if (!token || !headerToken(*token)) throw std::runtime_error("Invalid ElevenLabs session token");
    return *token;
}

std::string encodeAudio(const std::uint8_t* audio, std::size_t bytes) {
    std::string text;
    text.reserve((bytes + 2) / 3 * 4);
    for (std::size_t offset = 0; offset < bytes; offset += 3) {
        const unsigned int first = audio[offset];
        const unsigned int second = offset + 1 < bytes ? audio[offset + 1] : 0;
        const unsigned int third = offset + 2 < bytes ? audio[offset + 2] : 0;
        text.push_back(Base64[first >> 2]);
        text.push_back(Base64[((first & 3) << 4) | (second >> 4)]);
        text.push_back(offset + 1 < bytes ? Base64[((second & 15) << 2) | (third >> 6)] : '=');
        text.push_back(offset + 2 < bytes ? Base64[third & 63] : '=');
    }
    return text;
}

int base64Value(unsigned char byte) {
    if (byte >= 'A' && byte <= 'Z') return byte - 'A';
    if (byte >= 'a' && byte <= 'z') return byte - 'a' + 26;
    if (byte >= '0' && byte <= '9') return byte - '0' + 52;
    if (byte == '+') return 62;
    if (byte == '/') return 63;
    return -1;
}

void appendAudio(std::string_view text, std::vector<std::uint8_t>& audio) {
    if (text.empty()) return;
    if (text.size() % 4) throw std::runtime_error("Invalid ElevenLabs audio");
    const std::size_t padding = (text.back() == '=') + (text[text.size() - 2] == '=');
    if (text.size() / 4 * 3 - padding > MaxAnswer - audio.size()) {
        throw std::runtime_error("ElevenLabs audio reply is too long");
    }
    for (std::size_t offset = 0; offset < text.size(); offset += 4) {
        const bool last = offset + 4 == text.size();
        const int first = base64Value(text[offset]);
        const int second = base64Value(text[offset + 1]);
        const int third = last && padding == 2 ? 0 : base64Value(text[offset + 2]);
        const int fourth = last && padding ? 0 : base64Value(text[offset + 3]);
        if (first < 0 || second < 0 || third < 0 || fourth < 0 ||
            (last && padding == 2 && text[offset + 2] != '=') ||
            (last && padding && text[offset + 3] != '=')) {
            throw std::runtime_error("Invalid ElevenLabs audio");
        }
        audio.push_back(static_cast<std::uint8_t>((first << 2) | (second >> 4)));
        if (!last || padding < 2) audio.push_back(static_cast<std::uint8_t>((second << 4) | (third >> 2)));
        if (!last || !padding) audio.push_back(static_cast<std::uint8_t>((third << 6) | fourth));
    }
}

class RealtimeConnection {
public:
    RealtimeConnection(const std::string& token, const RequestGuard& guard)
        : guard_(guard), curl_(openTransfer(RealtimeUrl, "wss", guard)) {
        addHeader(headers_, "Sec-WebSocket-Protocol: realtime, openai-insecure-api-key." + token);
        setOption(curl_.get(), CURLOPT_HTTPHEADER, headers_.get());
        setOption(curl_.get(), CURLOPT_CONNECT_ONLY, 2L);
        const auto connected = curl_easy_perform(curl_.get());
        guard_.check();
        if (connected != CURLE_OK) throw std::runtime_error("Could not connect to ElevenLabs Realtime");
    }

    void send(const Json& event) {
        const auto message = event.dump();
        for (std::size_t offset = 0; offset < message.size();) {
            guard_.check();
            std::size_t sent = 0;
            const auto code = curl_ws_send(curl_.get(), message.data() + offset,
                                           message.size() - offset, &sent, 0, CURLWS_TEXT);
            if (code != CURLE_OK && code != CURLE_AGAIN) {
                throw std::runtime_error("Could not send ElevenLabs audio");
            }
            offset += sent;
            if (!sent) std::this_thread::sleep_for(10ms);
        }
    }

    std::optional<Json> receive(Clock::time_point until) {
        while (Clock::now() < until) {
            guard_.check();
            std::array<char, 4096> chunk;
            std::size_t read = 0;
            const curl_ws_frame* frame = nullptr;
            const auto code = curl_ws_recv(curl_.get(), chunk.data(), chunk.size(), &read, &frame);
            if (code == CURLE_AGAIN) {
                std::this_thread::sleep_for(10ms);
                continue;
            }
            if (code != CURLE_OK || !frame || (frame->flags & CURLWS_CLOSE)) {
                throw std::runtime_error("ElevenLabs voice connection closed");
            }
            if (frame->flags & (CURLWS_PING | CURLWS_PONG)) continue;
            if (!(frame->flags & CURLWS_TEXT)) {
                throw std::runtime_error("Invalid ElevenLabs voice event");
            }
            if (read > MaxEvent - partial_.size()) throw std::runtime_error("ElevenLabs voice event is too large");
            partial_.append(chunk.data(), read);
            if (frame->bytesleft || (frame->flags & CURLWS_CONT)) continue;

            auto event = Json::parse(partial_, nullptr, false);
            partial_.clear();
            const auto* type = stringField(event, "type");
            if (!type) throw std::runtime_error("Invalid ElevenLabs voice event");
            if (*type == "error") throw std::runtime_error("ElevenLabs rejected the voice request");
            return event;
        }
        return std::nullopt;
    }

private:
    const RequestGuard& guard_;
    HeaderList headers_{nullptr, curl_slist_free_all};
    CurlHandle curl_;
    std::string partial_;
};

void recordTranscript(const Json& event, VoiceAnswer& answer) {
    constexpr std::size_t MaxTranscript = 1024;
    const auto* transcript = stringField(event, "transcript");
    if (!transcript || transcript->size() > MaxTranscript) return;
    const auto& type = event.at("type").get_ref<const std::string&>();
    if (type == "conversation.item.input_audio_transcription.completed") answer.questionText = *transcript;
    if (type == "response.output_audio_transcript.done" || type == "response.audio_transcript.done") {
        answer.answerText = *transcript;
    }
}

void awaitEvent(RealtimeConnection& connection, const RequestGuard& guard,
                const char* expected, VoiceAnswer& answer) {
    while (const auto event = connection.receive(guard.deadline)) {
        if (event->at("type") == expected) return;
        recordTranscript(*event, answer);
    }
    throw std::runtime_error("Voice request timed out");
}

} // namespace

VoiceAnswer requestVoiceAnswer(const std::string& apiKey, const std::string& voice,
                               const std::vector<std::uint8_t>& question,
                               const std::string& instructions,
                               const std::function<bool()>& allowed) {
    if (question.empty() || question.size() % 2 || question.size() > MaxQuestion) {
        throw std::runtime_error("Invalid microphone audio for ElevenLabs");
    }
    if (!headerToken(apiKey) || voice.size() > 200 || instructions.size() > 32 * 1024) {
        throw std::runtime_error("Invalid ElevenLabs voice configuration");
    }

    const RequestGuard guard{allowed};
    const auto token = ephemeralSecret(apiKey, voice, instructions, guard);
    RealtimeConnection connection(token, guard);
    VoiceAnswer answer;
    awaitEvent(connection, guard, "session.created", answer);

    constexpr std::size_t ChunkBytes = PcmBytesPerSecond / 10;
    for (std::size_t offset = 0; offset < question.size(); offset += ChunkBytes) {
        const auto size = std::min(ChunkBytes, question.size() - offset);
        connection.send({{"type", "input_audio_buffer.append"},
                         {"audio", encodeAudio(question.data() + offset, size)}});
    }
    connection.send({{"type", "input_audio_buffer.commit"}});
    awaitEvent(connection, guard, "input_audio_buffer.committed", answer);
    connection.send({{"type", "response.create"}});

    while (const auto event = connection.receive(guard.deadline)) {
        recordTranscript(*event, answer);
        const auto& type = event->at("type").get_ref<const std::string&>();
        if (type == "response.output_audio.delta" || type == "response.audio.delta") {
            const auto* audio = stringField(*event, "delta");
            if (!audio) throw std::runtime_error("Invalid ElevenLabs audio");
            appendAudio(*audio, answer.pcm);
        }
        if (type == "response.done") {
            const auto response = event->find("response");
            const auto* status = response == event->end() ? nullptr : stringField(*response, "status");
            if (!status || *status != "completed" || answer.pcm.empty() || answer.pcm.size() % 2) {
                throw std::runtime_error("ElevenLabs did not complete an audio reply");
            }
            // Input transcription can finish independently of response generation.
            const auto transcriptDeadline = std::min(guard.deadline, Clock::now() + 400ms);
            while (answer.questionText.empty() || answer.answerText.empty()) {
                try {
                    const auto trailing = connection.receive(transcriptDeadline);
                    if (!trailing) break;
                    recordTranscript(*trailing, answer);
                } catch (const std::runtime_error&) {
                    break;
                }
            }
            guard.check();
            return answer;
        }
    }
    throw std::runtime_error("Voice request timed out");
}

} // namespace clio
