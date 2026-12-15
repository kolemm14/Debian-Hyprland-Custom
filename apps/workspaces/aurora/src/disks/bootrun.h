// What Disk Manag3r does to make a bootable drive: choosing the image, and running the program that writes it (as root, through pkexec). Included once by
// part3d.cpp, inside its anonymous namespace (after ui.h, before window.h).
#pragma once
#include "bootimage.h"

void wake();
void say(const std::string& msg);

// ---- the image -----------------------------------------------------------------------------------------------------------------------------------
// The file dialog runs in a thread of its own; the image is read there too (a few kilobytes), and the result waits under the mutex.
void chooseIso() {
    {
        std::lock_guard<std::mutex> lock(g.mutex);
        if (g.boot.step != Boot::Setup || g.boot.choosing) return;
        g.boot.choosing = true;
    }
    std::thread([] {
        bool ok = false;
        const std::string title = T("Choose an ISO image");
        std::string out = runCapture({"zenity", "--file-selection", "--title=" + title, "--filename=" + homeDir() + "/Downloads/", "--file-filter=ISO | *.iso *.ISO"}, 0, ok);
        while (!out.empty() && (out.back() == '\n' || out.back() == '\r')) out.pop_back();
        dm::IsoInfo info;
        if (ok && !out.empty()) {
            const int fd = open(out.c_str(), O_RDONLY | O_CLOEXEC);
            info = dm::readIsoInfo(fd);
            if (fd >= 0) close(fd);
        }
        {
            std::lock_guard<std::mutex> lock(g.mutex);
            if (ok && !out.empty()) { g.boot.iso = out; g.boot.info = info; g.boot.hasInfo = true; }
            g.boot.choosing = false;
        }
        wake();
    }).detach();
}

// ---- the check before writing --------------------------------------------------------------------------------------------------------------------
enum class Ready { Yes, NoImage, BadImage, NotHybrid, TooSmall, Blocked, NotConfirmed };
Ready readiness(const dm::Disk& d) {  // (the caller holds g.mutex)
    if (!g.boot.hasInfo) return Ready::NoImage;
    if (!g.boot.info.valid) return Ready::BadImage;
    if (!g.boot.info.hybrid) return Ready::NotHybrid;
    if (dm::writeBlock(d) != dm::Block::None) return Ready::Blocked;
    if (d.size < g.boot.info.size) return Ready::TooSmall;
    if (g.boot.typed != d.name) return Ready::NotConfirmed;
    return Ready::Yes;
}

// ---- the writing ---------------------------------------------------------------------------------------------------------------------------------
std::string helperPath() {
    char buf[4096];
    const ssize_t n = readlink("/proc/self/exe", buf, sizeof buf - 1);
    if (n <= 0) return "";
    const std::string self(buf, static_cast<size_t>(n));
    return self.substr(0, self.rfind('/') + 1) + "end4pC-part3d-write";
}

std::string failText(const std::string& code) {
    if (code == "blocked") return T("That drive is protected: it cannot be written.");
    if (code == "notfound") return T("The drive is not there any more.");
    if (code == "changed") return T("The drive is not the one that was shown.");
    if (code == "small") return T("The drive is too small for this image.");
    if (code == "notiso") return T("This file is not an ISO image.");
    if (code == "nothybrid") return T("This image cannot be written as it is: it is not a hybrid image.");
    if (code == "image") return T("The image could not be opened.");
    if (code == "busy") return T("The drive is in use.");
    if (code == "unmount") return T("The drive could not be unmounted.");
    if (code == "read") return T("The image could not be read.");
    if (code == "write") return T("Writing to the drive failed.");
    if (code == "verify") return T("What the drive holds is not the same as the image: it was not written correctly.");
    if (code == "cancelled") return T("Stopped. The drive is left half written.");
    if (code == "authorize") return T("It was not authorized.");
    return T("Something went wrong.");
}

void finishWrite(Boot::Step step, const std::string& error) {
    {
        std::lock_guard<std::mutex> lock(g.mutex);
        g.boot.step = step;
        g.boot.error = error;
        if (g.boot.stopFd >= 0) { close(g.boot.stopFd); g.boot.stopFd = -1; }
    }
    wake();
}

// Reads the lines the writing program prints: STAGE, PROGRESS, DONE, ERROR.
void followWriter(int fd, std::string& error, bool& done) {
    std::string pending;
    char buf[1024];
    ssize_t n;
    while ((n = read(fd, buf, sizeof buf)) > 0) {
        pending.append(buf, static_cast<size_t>(n));
        size_t nl;
        while ((nl = pending.find('\n')) != std::string::npos) {
            const std::string line = pending.substr(0, nl);
            pending.erase(0, nl + 1);
            std::istringstream in(line);
            std::string word, a;
            in >> word;
            if (word == "STAGE") {
                in >> a;
                std::lock_guard<std::mutex> lock(g.mutex);
                g.boot.stage = a;
                g.boot.done = 0;
                g.boot.stageStarted = Clock::now();
            } else if (word == "PROGRESS") {
                unsigned long long at = 0, total = 0;
                in >> a >> at >> total;
                std::lock_guard<std::mutex> lock(g.mutex);
                g.boot.done = at;
                g.boot.total = total;
            } else if (word == "DONE") done = true;
            else if (word == "ERROR") { in >> a; error = a; }
            wake();
        }
    }
}

void startWrite() {
    std::string iso, dev, size;
    {
        std::lock_guard<std::mutex> lock(g.mutex);
        const dm::Disk* d = current();
        if (!d || readiness(*d) != Ready::Yes || g.boot.step != Boot::Setup) return;
        iso = g.boot.iso;
        dev = d->path;
        size = std::to_string(d->size);
        g.boot.step = Boot::Running;
        g.boot.stage = "unmount";
        g.boot.done = g.boot.total = 0;
        g.boot.started = g.boot.stageStarted = Clock::now();
        g.boot.error.clear();
    }
    const std::string helper = helperPath();
    int toHelper[2], fromHelper[2];
    if (helper.empty() || pipe2(toHelper, O_CLOEXEC) != 0) { finishWrite(Boot::Failed, failText("")); return; }
    if (pipe2(fromHelper, O_CLOEXEC) != 0) { close(toHelper[0]); close(toHelper[1]); finishWrite(Boot::Failed, failText("")); return; }
    const pid_t pid = fork();
    if (pid < 0) { for (int fd : {toHelper[0], toHelper[1], fromHelper[0], fromHelper[1]}) close(fd); finishWrite(Boot::Failed, failText("")); return; }
    if (pid == 0) {
        dup2(toHelper[0], 0);
        dup2(fromHelper[1], 1);
        const int null = open("/dev/null", O_WRONLY);
        if (null >= 0) dup2(null, 2);
        execlp("pkexec", "pkexec", helper.c_str(), iso.c_str(), dev.c_str(), size.c_str(), static_cast<char*>(nullptr));
        _exit(127);
    }
    close(toHelper[0]);
    close(fromHelper[1]);
    { std::lock_guard<std::mutex> lock(g.mutex); g.boot.stopFd = toHelper[1]; }
    const int readFd = fromHelper[0];
    std::thread([pid, readFd] {
        std::string error;
        bool done = false;
        followWriter(readFd, error, done);
        close(readFd);
        int status = 0;
        waitpid(pid, &status, 0);
        if (done) finishWrite(Boot::Done, "");
        else if (!error.empty()) finishWrite(Boot::Failed, failText(error));
        else finishWrite(Boot::Failed, failText(WIFEXITED(status) && (WEXITSTATUS(status) == 126 || WEXITSTATUS(status) == 127) ? "authorize" : ""));
    }).detach();
}

// A line to the program (or closing the way to it) stops the writing at the next block.
void stopWrite() {
    std::lock_guard<std::mutex> lock(g.mutex);
    if (g.boot.step == Boot::Running && g.boot.stopFd >= 0) { if (write(g.boot.stopFd, "stop\n", 5) < 0) {} }
}

void openBoot() {
    std::lock_guard<std::mutex> lock(g.mutex);
    const dm::Disk* d = current();
    if (!d || dm::writeBlock(*d) != dm::Block::None) return;
    g.boot.open = true;
    g.boot.step = Boot::Setup;
    g.boot.typed.clear();
    g.boot.error.clear();
}
void closeBoot() {
    std::lock_guard<std::mutex> lock(g.mutex);
    if (g.boot.step == Boot::Running) return;
    g.boot.open = false;
    g.boot.step = Boot::Setup;
    g.boot.typed.clear();
    g.boot.error.clear();
}
// After a failure or a success the same drive can be tried again.
void resetBoot() {
    std::lock_guard<std::mutex> lock(g.mutex);
    if (g.boot.step == Boot::Running) return;
    g.boot.step = Boot::Setup;
    g.boot.typed.clear();
    g.boot.error.clear();
}
