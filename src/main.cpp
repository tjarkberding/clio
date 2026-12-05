#include "dashboard.hpp"
#ifdef CLIO_PUSH_TO_TALK
#include "push_to_talk.hpp"
#endif

#include <chrono>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <optional>
#include <string>
#include <utility>

#include <httplib.h>

namespace {

std::string environment(const char* key, const char* fallback) {
    const auto* value = std::getenv(key);
    return value && *value ? value : fallback;
}

clio::Seconds secondsNow() {
    using namespace std::chrono;
    return duration_cast<seconds>(system_clock::now().time_since_epoch()).count();
}

void jsonResponse(httplib::Response& response, const clio::Json& data, int status = 200) {
    response.status = status;
    response.set_header("Cache-Control", "no-store");
    response.set_content(data.dump(), "application/json; charset=utf-8");
}

template <typename Action>
void handle(httplib::Response& response, Action action) {
    try {
        jsonResponse(response, action());
    } catch (const clio::Json::parse_error&) {
        jsonResponse(response, {{"error", "Expected a valid JSON request body."}}, 400);
    } catch (const std::invalid_argument& error) {
        jsonResponse(response, {{"error", error.what()}}, 400);
    } catch (const clio::Conflict& error) {
        jsonResponse(response, {{"error", error.what()}}, 409);
    } catch (const std::exception& error) {
        std::cerr << "Dashboard request failed: " << error.what() << '\n';
        jsonResponse(response, {{"error", "Clio could not complete this request."}}, 500);
    }
}

int listenPort() {
    const auto text = environment("CLIO_PORT", "8080");
    std::size_t parsed = 0;
    const auto port = std::stoi(text, &parsed);
    if (parsed != text.size() || port < 1 || port > 65535) {
        throw std::invalid_argument("CLIO_PORT must be a port number from 1 to 65535.");
    }
    return port;
}

#ifdef CLIO_PUSH_TO_TALK
clio::PushToTalkConfig voiceConfig() {
    const auto pinText = environment("CLIO_PTT_GPIO", "17");
    std::size_t parsed = 0;
    const auto pin = std::stoul(pinText, &parsed);
    if (parsed != pinText.size() || pin > 27) {
        throw std::invalid_argument("CLIO_PTT_GPIO must be a BCM GPIO number from 0 to 27.");
    }
    return {
        environment("CLIO_GPIO_CHIP", "/dev/gpiochip0"),
        static_cast<unsigned int>(pin),
        environment("CLIO_ALSA_MIC", "default"),
        environment("CLIO_ELEVENLABS_KEY_FILE", "/run/secrets/elevenlabs_api_key"),
        environment("CLIO_ELEVENLABS_VOICE_ID", "rBkiq5ZQ43ogwd6i4uIQ")
    };
}
#endif

} // namespace

int main() {
    try {
        const auto host = environment("CLIO_HOST", "0.0.0.0");
        const auto port = listenPort();
        const auto publicDirectory = environment("CLIO_PUBLIC_DIR", "public");
        const auto demo = environment("CLIO_DEMO", "0");
        const auto tracking = environment("CLIO_TRACKING", "timer");
        if (tracking != "timer" && tracking != "companion") {
            throw std::invalid_argument("CLIO_TRACKING must be companion or timer.");
        }
        const auto localAudio = environment("CLIO_LOCAL_AUDIO", "0");
        std::optional<std::string> playbackDevice;
        if (localAudio == "1" || localAudio == "true") {
            playbackDevice = environment("CLIO_ALSA_DEVICE", "default");
        }
        clio::Dashboard dashboard(environment("CLIO_DATA_DIR", "data"), demo == "1" || demo == "true",
                                  std::filesystem::path(publicDirectory) / "audio", std::move(playbackDevice),
                                  tracking == "companion");

        httplib::Server server;
        server.set_payload_max_length(4096);
        if (!server.set_mount_point("/", publicDirectory)) {
            throw std::runtime_error("Could not serve the public directory: " + publicDirectory);
        }
        server.Get("/api/health", [](const httplib::Request&, httplib::Response& response) {
            jsonResponse(response, {{"status", "ok"}});
        });
        server.Get("/api/state", [&](const httplib::Request&, httplib::Response& response) {
            handle(response, [&] { return dashboard.state(secondsNow()); });
        });
        server.Put("/api/settings", [&](const httplib::Request& request, httplib::Response& response) {
            handle(response, [&] { return dashboard.setSettings(clio::Json::parse(request.body), secondsNow()); });
        });
        server.Post("/api/timer", [&](const httplib::Request& request, httplib::Response& response) {
            handle(response, [&] { return dashboard.timerCommand(clio::Json::parse(request.body), secondsNow()); });
        });
        server.Post("/api/observation", [&](const httplib::Request& request, httplib::Response& response) {
            handle(response, [&] { return dashboard.observe(clio::Json::parse(request.body), secondsNow()); });
        });
        server.Post("/api/companion", [&](const httplib::Request& request, httplib::Response& response) {
            handle(response, [&] { return dashboard.reportCompanion(clio::Json::parse(request.body), secondsNow()); });
        });

        const auto voice = environment("CLIO_PUSH_TO_TALK", "0");
        const bool enableVoice = voice == "1" || voice == "true";
#ifdef CLIO_PUSH_TO_TALK
        std::optional<clio::PushToTalk> pushToTalk;
        if (enableVoice) {
            try {
                if (localAudio != "1" && localAudio != "true") {
                    throw std::invalid_argument("Enable CLIO_LOCAL_AUDIO for push-to-talk playback.");
                }
                pushToTalk.emplace(dashboard, voiceConfig());
            } catch (const std::exception& error) {
                dashboard.setVoiceQuestionStatus("unavailable");
                std::cerr << "Clio push-to-talk is unavailable: " << error.what() << '\n';
            }
        }
#else
        if (enableVoice) {
            dashboard.setVoiceQuestionStatus("unavailable");
            std::cerr << "This Clio build does not include push-to-talk support.\n";
        }
#endif

        std::cout << "Clio dashboard listening on " << host << ':' << port << std::endl;
        if (!server.listen(host.c_str(), port)) {
            std::cerr << "Could not bind the Clio web server.\n";
            return 1;
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
