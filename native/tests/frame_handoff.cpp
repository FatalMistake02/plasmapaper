#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <iostream>
#include <utility>
#include "TripleSwapchain.hpp"
struct alignas(8) Frame { unsigned id; };
class Queue final : public wallpaper::TripleSwapchain<Frame> {
public:
    Frame frames[3]{{0},{1},{2}};
    std::function<void()> beforeExchange;
    uint width() const override { return 1; }
    uint height() const override { return 1; }
protected:
    std::atomic<Frame*>& presented() override {
        auto callback=std::exchange(beforeExchange,{});
        if(callback) callback();
        return shown;
    }
    std::atomic<Frame*>& ready() override { return available; }
    std::atomic<Frame*>& inprogress() override { return drawing; }
private:
    std::atomic<Frame*> shown{&frames[0]},available{&frames[1]},drawing{&frames[2]};
};
int main() {
    Queue queue;
    queue.renderFrame();
    queue.beforeExchange=[&] { queue.renderFrame(); };
    auto* frame=queue.eatFrame();
    if(!frame || frame->id!=1) return EXIT_FAILURE;
    if(queue.eatFrame()!=nullptr) {
        std::cerr << "An old buffer was presented without a new frame\n";
        return EXIT_FAILURE;
    }
    queue.renderFrame();
    if(queue.eatFrame()==nullptr) return EXIT_FAILURE;
    std::cout << "Frame handoff passed\n";
}
