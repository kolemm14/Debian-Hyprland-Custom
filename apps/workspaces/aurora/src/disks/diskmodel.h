// What Disk Manag3r knows about the disks of the machine, and how it reads what `lsblk` prints. No drawing and no process here, so the tests (tests/disks)
// can run it alone. Everything that decides whether a disk may be written to (isSystem, writeBlock) is here too, and is tested.
#pragma once
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

namespace dm {

constexpr uint64_t kMiB = 1024ull * 1024;
constexpr uint64_t kFreeMin = kMiB;  // a gap smaller than this between two partitions is alignment, not free space

struct Part {
    std::string name, path, fstype, label, uuid, partlabel;
    std::vector<std::string> mounts;
    uint64_t size = 0, start = 0, used = 0;  // bytes
    bool hasUsed = false;
    int number = 0;
    bool mounted() const { return !mounts.empty(); }
};

struct Disk {
    std::string name, path, model, vendor, tran, serial, pttype;
    uint64_t size = 0, sector = 512;
    bool removable = false, hotplug = false, readonly = false, rotational = false, optical = false;
    Part whole;  // what is on the device itself when it has no partitions (a filesystem, or an ISO written as it is)
    std::vector<Part> parts;
    bool usb() const { return tran == "usb"; }
};

inline std::string trimmed(const std::string& s) {
    const size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    return s.substr(a, s.find_last_not_of(" \t\r\n") - a + 1);
}

// lsblk escapes what is not plain text as \xHH (a space is \x20).
inline std::string unescape(const std::string& s) {
    std::string out;
    for (size_t i = 0; i < s.size(); i++) {
        if (s[i] == '\\' && i + 3 < s.size() && s[i + 1] == 'x' && std::isxdigit(static_cast<unsigned char>(s[i + 2])) && std::isxdigit(static_cast<unsigned char>(s[i + 3]))) {
            out += static_cast<char>(std::strtol(s.substr(i + 2, 2).c_str(), nullptr, 16));
            i += 3;
        } else out += s[i];
    }
    return out;
}

// One line of `lsblk -P`: KEY="value" KEY="value" ...
struct Row {
    std::vector<std::pair<std::string, std::string>> f;
    std::string get(const std::string& k) const {
        for (const auto& p : f) if (p.first == k) return p.second;
        return "";
    }
};
inline Row parseRow(const std::string& line) {
    Row row;
    size_t i = 0;
    while (i < line.size()) {
        const size_t eq = line.find("=\"", i);
        if (eq == std::string::npos) break;
        const size_t end = line.find('"', eq + 2);
        if (end == std::string::npos) break;
        row.f.emplace_back(trimmed(line.substr(i, eq - i)), unescape(line.substr(eq + 2, end - eq - 2)));
        i = end + 1;
    }
    return row;
}

inline uint64_t number(const std::string& s) { return s.empty() ? 0 : std::strtoull(s.c_str(), nullptr, 10); }
inline std::vector<std::string> splitLines(const std::string& s) {
    std::vector<std::string> out;
    size_t from = 0;
    while (from <= s.size()) {
        const size_t to = s.find('\n', from);
        out.push_back(s.substr(from, to == std::string::npos ? std::string::npos : to - from));
        if (to == std::string::npos) break;
        from = to + 1;
    }
    return out;
}
inline int partNumber(const std::string& name) {  // sda2 -> 2, nvme0n1p3 -> 3
    size_t e = name.size(), b = e;
    while (b > 0 && std::isdigit(static_cast<unsigned char>(name[b - 1]))) b--;
    return b < e ? std::atoi(name.c_str() + b) : 0;
}

inline Part toPart(const Row& r, uint64_t sector) {
    Part p;
    p.name = r.get("NAME");
    p.path = r.get("PATH");
    p.fstype = r.get("FSTYPE");
    p.label = r.get("LABEL");
    p.uuid = r.get("UUID");
    p.partlabel = r.get("PARTLABEL");
    p.size = number(r.get("SIZE"));
    p.start = number(r.get("START")) * sector;
    p.hasUsed = !r.get("FSUSED").empty();
    p.used = number(r.get("FSUSED"));
    p.number = partNumber(p.name);
    for (const std::string& m : splitLines(r.get("MOUNTPOINTS"))) if (!trimmed(m).empty()) p.mounts.push_back(trimmed(m));
    return p;
}

// The command that makes the text parseLsblk reads (kept here so the test and the program agree on the columns).
inline std::vector<std::string> lsblkCommand() {
    return {"lsblk", "-P", "-b", "-o", "NAME,PATH,PKNAME,SIZE,TYPE,RM,HOTPLUG,TRAN,MODEL,VENDOR,FSTYPE,LABEL,UUID,PARTLABEL,MOUNTPOINTS,FSUSED,PTTYPE,RO,START,LOG-SEC,ROTA,SERIAL"};
}

inline std::vector<Disk> parseLsblk(const std::string& out) {
    std::vector<Disk> disks;
    std::vector<Row> rows;
    for (const std::string& l : splitLines(out)) {
        Row r = parseRow(l);
        if (!r.f.empty()) rows.push_back(std::move(r));
    }
    for (const Row& r : rows) {  // the disks first
        const std::string type = r.get("TYPE"), name = r.get("NAME");
        if ((type != "disk" && type != "rom") || name.rfind("zram", 0) == 0 || name.rfind("ram", 0) == 0) continue;
        Disk d;
        d.name = name;
        d.path = r.get("PATH");
        d.model = trimmed(r.get("MODEL"));
        d.vendor = trimmed(r.get("VENDOR"));
        d.tran = r.get("TRAN");
        d.serial = trimmed(r.get("SERIAL"));
        d.pttype = r.get("PTTYPE");
        d.size = number(r.get("SIZE"));
        d.sector = std::max<uint64_t>(512, number(r.get("LOG-SEC")));
        d.removable = r.get("RM") == "1";
        d.hotplug = r.get("HOTPLUG") == "1";
        d.readonly = r.get("RO") == "1";
        d.rotational = r.get("ROTA") == "1";
        d.optical = type == "rom";
        d.whole = toPart(r, d.sector);
        disks.push_back(std::move(d));
    }
    for (const Row& r : rows) {  // then their partitions
        if (r.get("TYPE") != "part") continue;
        for (Disk& d : disks)
            if (d.name == r.get("PKNAME")) { d.parts.push_back(toPart(r, d.sector)); break; }
    }
    for (Disk& d : disks) std::sort(d.parts.begin(), d.parts.end(), [](const Part& a, const Part& b) { return a.start < b.start; });
    return disks;
}

// ---- the bar: the partitions and the gaps between them, in order ---------------------------------------------------------------------------------
struct Segment { uint64_t start = 0, size = 0; int part = -1; };  // part: index into Disk::parts, -1 for free space

inline std::vector<Segment> segments(const Disk& d) {
    std::vector<Segment> out;
    if (d.parts.empty()) {
        if (d.size) out.push_back({0, d.size, d.whole.fstype.empty() ? -1 : -2});  // -2: the whole device holds a filesystem
        return out;
    }
    uint64_t at = 0;
    for (size_t i = 0; i < d.parts.size(); i++) {
        const Part& p = d.parts[i];
        if (p.start >= at + kFreeMin) out.push_back({at, p.start - at, -1});
        out.push_back({p.start, p.size, static_cast<int>(i)});
        at = std::max(at, p.start + p.size);
    }
    if (d.size >= at + kFreeMin) out.push_back({at, d.size - at, -1});
    return out;
}

// ---- what may be written to ---------------------------------------------------------------------------------------------------------------------
inline bool protectedMount(const std::string& m) {
    static const char* const kSystem[] = {"/", "/boot", "/boot/efi", "/efi", "/home", "/usr", "/var", "/etc", "/opt", "/nix", "[SWAP]"};
    for (const char* s : kSystem) if (m == s) return true;
    return false;
}
// The disk holds the system: something of it is mounted where the running system lives (or it is swap).
inline bool isSystem(const Disk& d) {
    for (const std::string& m : d.whole.mounts) if (protectedMount(m)) return true;
    for (const Part& p : d.parts) for (const std::string& m : p.mounts) if (protectedMount(m)) return true;
    return false;
}
inline bool anyMounted(const Disk& d) {
    if (d.whole.mounted()) return true;
    return std::any_of(d.parts.begin(), d.parts.end(), [](const Part& p) { return p.mounted(); });
}
enum class Block { None, System, Optical, ReadOnly, Internal, Empty };
// Why a disk must not be the target of a write of a whole image (a bootable drive): None when it may. Only USB or removable drives are offered.
inline Block writeBlock(const Disk& d) {
    if (d.optical) return Block::Optical;
    if (isSystem(d)) return Block::System;
    if (d.readonly) return Block::ReadOnly;
    if (d.size == 0) return Block::Empty;
    if (!d.usb() && !(d.removable && d.hotplug)) return Block::Internal;
    return Block::None;
}

// ---- sizes ---------------------------------------------------------------------------------------------------------------------------------------
inline std::string humanSize(uint64_t bytes) {
    static const char* const kUnit[] = {"B", "KiB", "MiB", "GiB", "TiB", "PiB"};
    double v = static_cast<double>(bytes);
    int u = 0;
    while (v >= 1024 && u < 5) { v /= 1024; u++; }
    char buf[32];
    if (u == 0) std::snprintf(buf, sizeof buf, "%llu B", static_cast<unsigned long long>(bytes));
    else std::snprintf(buf, sizeof buf, v >= 100 ? "%.0f %s" : v >= 10 ? "%.1f %s" : "%.2f %s", v, kUnit[u]);
    return buf;
}

}  // namespace dm
