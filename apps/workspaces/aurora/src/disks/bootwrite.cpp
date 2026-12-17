// The part of Disk Manag3r that runs as root (pkexec) to write an image to a drive. It does not trust the window that started it: it looks at the drive again
// and refuses anything that is not a whole USB or removable drive that holds nothing of the running system (the rules are in diskmodel.h and bootimage.h,
// tested), unmounts it, writes the image, forces it onto the device, reads it back and compares it.
//   end4pC-part3d-write <image.iso> </dev/sdX> <size of the drive in bytes>
// It answers in lines on its output: STAGE <name>, PROGRESS <stage> <done> <total>, DONE or ERROR <code>. A line on its input (or its closing) stops it.
#include <linux/fs.h>
#include <poll.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <sys/wait.h>

#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "bootimage.h"

namespace {
using Clock = std::chrono::steady_clock;

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"  // (this program does not hand text to a clipboard)
#include "../gui/proc.h"
#pragma GCC diagnostic pop

int fail(const char* code) {
    std::printf("ERROR %s\n", code);
    std::fflush(stdout);
    return 1;
}

// The window asks to stop with a line on the input, or by closing it.
bool askedToStop() {
    pollfd p{0, POLLIN, 0};
    if (poll(&p, 1, 0) <= 0) return false;
    char c[16];
    if (read(0, c, sizeof c) < 0 && errno == EINTR) return false;
    return true;  // a line, or the end of the input: both mean stop
}

// Opens the image as the user who asked (pkexec keeps who that was), so that root does not read what the user could not.
int openImage(const char* path) {
    const char* uid = std::getenv("PKEXEC_UID");
    const uid_t asked = uid ? static_cast<uid_t>(std::strtoul(uid, nullptr, 10)) : geteuid();
    const bool drop = geteuid() == 0 && asked != 0;
    if (drop && seteuid(asked) != 0) return -1;
    const int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (drop && seteuid(0) != 0) { if (fd >= 0) close(fd); return -1; }
    return fd;
}

void unmountAll(const dm::Disk& d, bool& ok) {
    std::vector<std::string> mounts = d.whole.mounts;
    for (const dm::Part& p : d.parts) mounts.insert(mounts.end(), p.mounts.begin(), p.mounts.end());
    for (const std::string& m : mounts) {
        bool done = false;
        runCapture({"umount", m}, 20000, done);
        if (!done) ok = false;
    }
}

const char* code(dm::Fail f) {
    switch (f) {
        case dm::Fail::Read: return "read";
        case dm::Fail::Write: return "write";
        case dm::Fail::Mismatch: return "verify";
        case dm::Fail::Cancelled: return "cancelled";
        default: return "";
    }
}

int run(int argc, char** argv) {
    if (argc != 4) return fail("usage");
    const std::string image = argv[1], dev = argv[2];
    const uint64_t expected = std::strtoull(argv[3], nullptr, 10);
    struct stat dst {};
    if (dev.rfind("/dev/", 0) != 0 || dev.find('/', 5) != std::string::npos || stat(dev.c_str(), &dst) != 0 || !S_ISBLK(dst.st_mode)) return fail("notfound");

    const int in = openImage(image.c_str());
    if (in < 0) return fail("image");
    const dm::IsoInfo info = dm::readIsoInfo(in);
    if (!info.valid) return fail("notiso");
    if (!info.hybrid) return fail("nothybrid");

    bool ok = false;
    std::vector<dm::Disk> disks = dm::parseLsblk(runCapture(dm::lsblkCommand(), 8000, ok));
    if (!ok) return fail("lsblk");
    const dm::Disk* target = nullptr;
    switch (dm::refusal(disks, dev, info.size, expected, &target)) {
        case dm::Refuse::None: break;
        case dm::Refuse::NotFound: return fail("notfound");
        case dm::Refuse::Blocked: return fail("blocked");
        case dm::Refuse::TooSmall: return fail("small");
        case dm::Refuse::Changed: return fail("changed");
    }

    std::printf("STAGE unmount\n");
    std::fflush(stdout);
    bool unmounted = true;
    unmountAll(*target, unmounted);
    if (!unmounted) return fail("unmount");

    const int out = open(dev.c_str(), O_RDWR | O_EXCL | O_CLOEXEC);  // O_EXCL on a block device: it fails when something still uses it
    if (out < 0) return fail(errno == EBUSY ? "busy" : "open");
    uint64_t bytes = 0;
    if (ioctl(out, BLKGETSIZE64, &bytes) != 0 || bytes != expected || bytes < info.size) return fail("changed");

    auto report = [&](const char* stage) {
        return [stage, &info](uint64_t done) {
            std::printf("PROGRESS %s %llu %llu\n", stage, static_cast<unsigned long long>(done), static_cast<unsigned long long>(info.size));
            std::fflush(stdout);
            return !askedToStop();
        };
    };
    std::printf("STAGE write\n");
    std::fflush(stdout);
    dm::Outcome o = dm::writeImage(in, out, info.size, report("write"));
    if (o.fail != dm::Fail::None) return fail(code(o.fail));

    ioctl(out, BLKFLSBUF, 0);  // what is read back now comes from the drive, not from memory
    posix_fadvise(out, 0, 0, POSIX_FADV_DONTNEED);
    std::printf("STAGE verify\n");
    std::fflush(stdout);
    o = dm::verifyImage(in, out, info.size, report("verify"));
    if (o.fail != dm::Fail::None) return fail(code(o.fail));

    ioctl(out, BLKRRPART, 0);  // the system reads the new partitions
    close(out);
    close(in);
    std::printf("DONE\n");
    std::fflush(stdout);
    return 0;
}
}  // namespace

int main(int argc, char** argv) {
    std::signal(SIGPIPE, SIG_IGN);
    return run(argc, argv);
}
