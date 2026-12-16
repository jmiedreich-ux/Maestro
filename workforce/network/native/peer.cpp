// One reliable ordered channel per enrolled peer. No IP forwarding or arbitrary sockets.
#include <rtc/rtc.hpp>
#include <algorithm>
#include <cstring>
#include <cstdlib>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {
constexpr auto label = "maestro/v1";
constexpr size_t limit = 4 * 1024 * 1024;
constexpr size_t chunk = 12000;
using Connection = rtc::PeerConnection;
using Channel = std::shared_ptr<rtc::DataChannel>;

struct Slot {
    std::mutex guard;
    Channel channel;
    Channel get() {
        std::lock_guard lock(guard);
        return channel;
    }
    void accept(Channel candidate) {
        std::lock_guard lock(guard);
        if (!channel && candidate->label() == label) channel = std::move(candidate);
        else candidate->close();
    }
};

// Only the channel handoff runs on a native callback thread. The caller serializes
// all API calls for a handle on one event loop and owns the reassembly buffer.
struct Peer {
    std::shared_ptr<Slot> slot = std::make_shared<Slot>();
    std::shared_ptr<Connection> pc;
    std::string pending;
    bool initiator;
    bool remote = false;
    Peer(bool dial, const char* servers, bool relay): initiator(dial) {
        rtc::Configuration cfg;
        if (std::getenv("MAESTRO_LOOPBACK_TEST")) cfg.bindAddress = "127.0.0.1";
        else if (const char* address = std::getenv("MAESTRO_BIND_ADDRESS"))
            cfg.bindAddress = address;
        cfg.maxMessageSize = chunk + 1;
        if (relay) cfg.iceTransportPolicy = rtc::TransportPolicy::Relay;
        std::istringstream input(servers);
        for (std::string url; std::getline(input, url);)
            if (!url.empty()) cfg.iceServers.emplace_back(url);
        pc = std::make_shared<Connection>(cfg);
        if (dial) slot->accept(pc->createDataChannel(label));
        else pc->onDataChannel([s=slot](Channel channel){s->accept(std::move(channel));});
    }
};
int copy(const std::string &value, char* dst, int capacity) {
    if (!dst || capacity < 0 || value.size() > static_cast<size_t>(capacity)) return -1;
    std::memcpy(dst, value.data(), value.size());
    return static_cast<int>(value.size());
}
}

EXPORT Peer* mn_create(int dial, const char *servers, int relay) noexcept {
    try { return new Peer(dial != 0, servers ? servers : "", relay != 0); }
    catch (...) { return nullptr; }
}
EXPORT void mn_close(Peer *p) noexcept { delete p; }
EXPORT int mn_description(Peer* p, char* dst, int capacity) noexcept {
    try {
        if (!p) return -1;
        if (p->pc->gatheringState() != Connection::GatheringState::Complete) return 0;
        auto desc=p->pc->localDescription();
        return desc ? copy(std::string(*desc),dst,capacity) : 0;
    } catch (...) { return -1; }
}
EXPORT int mn_remote(Peer* p, const char* sdp) noexcept {
    try {
        if (!p || !sdp || p->remote || std::strlen(sdp)>65536) return -1;
        p->pc->setRemoteDescription(rtc::Description(sdp, p->initiator ? "answer" : "offer"));
        p->remote=true;
        return 1;
    } catch (...) { return -1; }
}
EXPORT int mn_state(Peer* p) noexcept {
    try {
        if (!p) return -1;
        auto state=p->pc->state();
        if (state==Connection::State::Closed || state==Connection::State::Failed ||
            state==Connection::State::Disconnected) return -1;
        auto dc=p->slot->get();
        if (!dc) return 0;
        if (dc->isClosed()) return -1;
        if (!dc->isOpen()) return 0;
        rtc::Candidate local, remote;
        if (!p->pc->getSelectedCandidatePair(&local,&remote)) return 3;
        using Type=rtc::Candidate::Type;
        return local.type()==Type::Relayed || remote.type()==Type::Relayed ? 2 : 1;
    } catch (...) { return -1; }
}
EXPORT int mn_send(Peer* p,const char* data,int length) noexcept {
    try {
        if (!p || !data || length<=0 || length>static_cast<int>(limit)) return -1;
        auto dc=p->slot->get();
        if (!dc || !dc->isOpen()) return -1;
        if (dc->bufferedAmount()>limit) return 0;
        auto size=static_cast<size_t>(length);
        for (size_t off=0;off<size;off+=chunk) {
            size_t n=std::min(chunk,size-off);
            std::string frame(1,off+n==size?'F':'C');
            frame.append(data+off,n);
            dc->send(frame); // false means accepted into the transport buffer
        }
        return 1;
    } catch (...) { return -1; }
}
EXPORT int mn_receive(Peer* p,char* dst,int capacity) noexcept {
    try {
        if (!p) return -1;
        auto dc=p->slot->get();
        if (!dc) return 0;
        for (int i=0;i<64;++i) {
            auto value=dc->receive();
            if (!value) break;
            auto part=std::get_if<std::string>(&*value);
            if (!part || part->size()<2 || part->size()>chunk+1 ||
                (part->front()!='C' && part->front()!='F') ||
                p->pending.size()+part->size()-1>limit) return -1;
            p->pending.append(*part,1);
            if (part->front()=='F') {
                int n=copy(p->pending,dst,capacity);
                p->pending.clear();
                return n;
            }
        }
        return 0;
    } catch (...) { return -1; }
}
