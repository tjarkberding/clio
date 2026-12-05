#pragma once

#include <atomic>
#include <string>
#include <thread>

namespace clio {

class Dashboard;

struct PushToTalkConfig {
    std::string gpioChip;
    unsigned int gpioPin;
    std::string microphone;
    std::string apiKeyFile;
    std::string voice;
};

class PushToTalk {
public:
    PushToTalk(Dashboard& dashboard, PushToTalkConfig config);
    ~PushToTalk();

private:
    void run(PushToTalkConfig config);

    Dashboard& dashboard_;
    std::atomic<bool> running_{true};
    std::thread worker_;
};

} // namespace clio
