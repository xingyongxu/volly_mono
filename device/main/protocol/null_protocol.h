#pragma once

#include <string>

#include "protocol/protocol.h"

namespace edge_volly {

class NullProtocol final : public Protocol {
public:
    explicit NullProtocol(std::string reason);

    bool Start() override;
    bool OpenAudioChannel() override;
    void CloseAudioChannel(bool send_goodbye = true) override;
    bool IsAudioChannelOpened() const override;
    bool SendAudio(std::unique_ptr<AudioStreamPacket> packet) override;

protected:
    bool SendText(const std::string &text) override;

private:
    std::string reason_;
};

}  // namespace edge_volly
