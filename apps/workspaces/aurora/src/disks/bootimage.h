// Writing a disc image (an ISO of a distribution) to a whole drive so that it boots: what an image is, what may receive it, the copy and the check that it
// arrived. No window and no process here: the window uses readIsoInfo and refusal to tell what will happen, and the program that runs as root
// (bootwrite.cpp) uses all of it. The tests (tests/disks) run it on plain files.
#pragma once
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cerrno>
#include <cstring>
#include <functional>

#include "diskmodel.h"

namespace dm {

constexpr size_t kCopyBlock = 4 * kMiB;
constexpr off_t kPvdOffset = 16 * 2048;  // the first descriptor of an ISO 9660 image: sector 16
constexpr size_t kVolumeAt = 40, kVolumeLen = 32;

struct IsoInfo {
    bool valid = false;   // it is an ISO 9660 image
    bool hybrid = false;  // it also carries a partition table at its start, so it boots when copied byte for byte to a drive
    std::string volume;   // its name ("ARCH_202612")
    uint64_t size = 0;    // bytes of the file
};

inline IsoInfo readIsoInfo(int fd) {
    IsoInfo info;
    struct stat st {};
    if (fd < 0 || fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) return info;
    info.size = static_cast<uint64_t>(st.st_size);
    unsigned char pvd[2048];
    if (pread(fd, pvd, sizeof pvd, kPvdOffset) != static_cast<ssize_t>(sizeof pvd)) return info;
    if (pvd[0] != 1 || std::memcmp(pvd + 1, "CD001", 5) != 0) return info;
    info.valid = true;
    info.volume = trimmed(std::string(reinterpret_cast<char*>(pvd) + kVolumeAt, kVolumeLen));
    unsigned char mbr[512];
    info.hybrid = pread(fd, mbr, sizeof mbr, 0) == static_cast<ssize_t>(sizeof mbr) && mbr[510] == 0x55 && mbr[511] == 0xAA;
    return info;
}

// Why a drive cannot receive an image of `imageSize` bytes (None when it can). `found` is the drive of that path, if it is among `disks`.
enum class Refuse { None, NotFound, Blocked, TooSmall, Changed };
inline Refuse refusal(const std::vector<Disk>& disks, const std::string& path, uint64_t imageSize, uint64_t expectedSize, const Disk** found = nullptr) {
    if (found) *found = nullptr;
    for (const Disk& d : disks) {
        if (d.path != path) continue;
        if (found) *found = &d;
        if (writeBlock(d) != Block::None) return Refuse::Blocked;
        if (expectedSize != 0 && d.size != expectedSize) return Refuse::Changed;  // not the drive that was shown
        if (d.size < imageSize) return Refuse::TooSmall;
        return Refuse::None;
    }
    return Refuse::NotFound;
}

// ---- the copy and the check ----------------------------------------------------------------------------------------------------------------------
enum class Fail { None, Read, Write, Mismatch, Cancelled };
struct Outcome {
    Fail fail = Fail::None;
    uint64_t at = 0;  // where it went wrong (bytes)
};
using Progress = std::function<bool(uint64_t done)>;  // false: stop

inline bool readFull(int fd, unsigned char* buf, size_t n) {
    size_t got = 0;
    while (got < n) {
        const ssize_t r = read(fd, buf + got, n - got);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return false;
        got += static_cast<size_t>(r);
    }
    return true;
}
inline bool writeFull(int fd, const unsigned char* buf, size_t n) {
    size_t put = 0;
    while (put < n) {
        const ssize_t r = write(fd, buf + put, n - put);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return false;
        put += static_cast<size_t>(r);
    }
    return true;
}

// The first `size` bytes of `in` to `out`, in blocks, and then to the device itself (fsync).
inline Outcome writeImage(int in, int out, uint64_t size, const Progress& progress) {
    std::vector<unsigned char> buf(kCopyBlock);
    if (lseek(in, 0, SEEK_SET) < 0 || lseek(out, 0, SEEK_SET) < 0) return {Fail::Read, 0};
    for (uint64_t at = 0; at < size;) {
        const size_t n = static_cast<size_t>(std::min<uint64_t>(kCopyBlock, size - at));
        if (!readFull(in, buf.data(), n)) return {Fail::Read, at};
        if (!writeFull(out, buf.data(), n)) return {Fail::Write, at};
        at += n;
        if (progress && !progress(at)) return {Fail::Cancelled, at};
    }
    if (fsync(out) != 0) return {Fail::Write, size};
    return {};
}

// Reads the same bytes back from `out` and compares them with `in`. The caller drops what the system kept in memory of the device first, so what is
// compared is what the device holds.
inline Outcome verifyImage(int in, int out, uint64_t size, const Progress& progress) {
    std::vector<unsigned char> a(kCopyBlock), b(kCopyBlock);
    if (lseek(in, 0, SEEK_SET) < 0 || lseek(out, 0, SEEK_SET) < 0) return {Fail::Read, 0};
    for (uint64_t at = 0; at < size;) {
        const size_t n = static_cast<size_t>(std::min<uint64_t>(kCopyBlock, size - at));
        if (!readFull(in, a.data(), n) || !readFull(out, b.data(), n)) return {Fail::Read, at};
        if (std::memcmp(a.data(), b.data(), n) != 0) {
            size_t i = 0;
            while (a[i] == b[i]) i++;
            return {Fail::Mismatch, at + i};
        }
        at += n;
        if (progress && !progress(at)) return {Fail::Cancelled, at};
    }
    return {};
}

}  // namespace dm
