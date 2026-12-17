// The disk reading of Disk Manag3r: what `lsblk` prints becomes the disks, their partitions and the bar, and the rules of what may be written to.
#include <cstdio>
#include <cstdlib>

#include "../../src/disks/bootimage.h"
#include "../../src/disks/diskmodel.h"

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL line %d: %s\n", __LINE__, #cond); failures++; } } while (0)

// The output of `lsblk -P` on a machine with a SATA disk (the system) and a USB drive holding an Arch ISO (hybrid: an iso9660 partition and an EFI one).
static const char* kSample =
    "NAME=\"sda\" PATH=\"/dev/sda\" PKNAME=\"\" SIZE=\"480103981056\" TYPE=\"disk\" RM=\"0\" HOTPLUG=\"0\" TRAN=\"sata\" MODEL=\"KINGSTON SA400S37480G\" VENDOR=\"ATA     \" FSTYPE=\"\" LABEL=\"\" UUID=\"\" PARTLABEL=\"\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"gpt\" RO=\"0\" START=\"\" LOG-SEC=\"512\" ROTA=\"0\" SERIAL=\"50026B\"\n"
    "NAME=\"sda1\" PATH=\"/dev/sda1\" PKNAME=\"sda\" SIZE=\"1048576\" TYPE=\"part\" RM=\"0\" HOTPLUG=\"0\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"vfat\" LABEL=\"\" UUID=\"8087-B444\" PARTLABEL=\"BIOSBOOT\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"gpt\" RO=\"0\" START=\"2048\" LOG-SEC=\"512\" ROTA=\"0\" SERIAL=\"\"\n"
    "NAME=\"sda3\" PATH=\"/dev/sda3\" PKNAME=\"sda\" SIZE=\"479028125184\" TYPE=\"part\" RM=\"0\" HOTPLUG=\"0\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"ext4\" LABEL=\"\" UUID=\"a992\" PARTLABEL=\"ROOT\" MOUNTPOINTS=\"/\" FSUSED=\"131601063936\" PTTYPE=\"gpt\" RO=\"0\" START=\"2101248\" LOG-SEC=\"512\" ROTA=\"0\" SERIAL=\"\"\n"
    "NAME=\"sda2\" PATH=\"/dev/sda2\" PKNAME=\"sda\" SIZE=\"1073741824\" TYPE=\"part\" RM=\"0\" HOTPLUG=\"0\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"vfat\" LABEL=\"EFIBOOT\" UUID=\"AED5\" PARTLABEL=\"EFIBOOT\" MOUNTPOINTS=\"/boot\" FSUSED=\"71131136\" PTTYPE=\"gpt\" RO=\"0\" START=\"4096\" LOG-SEC=\"512\" ROTA=\"0\" SERIAL=\"\"\n"
    "NAME=\"sdb\" PATH=\"/dev/sdb\" PKNAME=\"\" SIZE=\"15518924800\" TYPE=\"disk\" RM=\"1\" HOTPLUG=\"1\" TRAN=\"usb\" MODEL=\"USB Flash Drive\" VENDOR=\"ADATA   \" FSTYPE=\"iso9660\" LABEL=\"ARCH_202608\" UUID=\"2026-08-01\" PARTLABEL=\"\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"dos\" RO=\"0\" START=\"\" LOG-SEC=\"512\" ROTA=\"1\" SERIAL=\"2781\"\n"
    "NAME=\"sdb1\" PATH=\"/dev/sdb1\" PKNAME=\"sdb\" SIZE=\"1326415872\" TYPE=\"part\" RM=\"1\" HOTPLUG=\"1\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"iso9660\" LABEL=\"ARCH_202608\" UUID=\"2026-08-01\" PARTLABEL=\"\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"dos\" RO=\"0\" START=\"64\" LOG-SEC=\"512\" ROTA=\"1\" SERIAL=\"\"\n"
    "NAME=\"sdb2\" PATH=\"/dev/sdb2\" PKNAME=\"sdb\" SIZE=\"270532608\" TYPE=\"part\" RM=\"1\" HOTPLUG=\"1\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"vfat\" LABEL=\"ARCHISO_EFI\" UUID=\"6A6D\" PARTLABEL=\"\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"dos\" RO=\"0\" START=\"2590720\" LOG-SEC=\"512\" ROTA=\"1\" SERIAL=\"\"\n"
    "NAME=\"sr0\" PATH=\"/dev/sr0\" PKNAME=\"\" SIZE=\"1073741312\" TYPE=\"rom\" RM=\"1\" HOTPLUG=\"0\" TRAN=\"sata\" MODEL=\"hp DVD-ROM SN-108FB\" VENDOR=\"hp      \" FSTYPE=\"\" LABEL=\"\" UUID=\"\" PARTLABEL=\"\" MOUNTPOINTS=\"\" FSUSED=\"\" PTTYPE=\"\" RO=\"1\" START=\"\" LOG-SEC=\"512\" ROTA=\"0\" SERIAL=\"S12J\"\n"
    "NAME=\"zram0\" PATH=\"/dev/zram0\" PKNAME=\"\" SIZE=\"4294967296\" TYPE=\"disk\" RM=\"0\" HOTPLUG=\"0\" TRAN=\"\" MODEL=\"\" VENDOR=\"\" FSTYPE=\"swap\" LABEL=\"\" UUID=\"\" PARTLABEL=\"\" MOUNTPOINTS=\"[SWAP]\" FSUSED=\"\" PTTYPE=\"\" RO=\"0\" START=\"\" LOG-SEC=\"4096\" ROTA=\"0\" SERIAL=\"\"\n";


// A plain file of `size` bytes standing for an image or a drive: pattern bytes, with the ISO 9660 mark and the partition mark when asked.
static int makeFile(uint64_t size, bool iso, bool hybrid, unsigned char seed = 7) {
    char name[] = "/tmp/part3d-test-XXXXXX";
    const int fd = mkstemp(name);
    unlink(name);
    std::vector<unsigned char> data(size);
    for (size_t i = 0; i < data.size(); i++) data[i] = static_cast<unsigned char>((i * 31 + seed) & 0xFF);
    if (iso) {
        unsigned char* pvd = data.data() + dm::kPvdOffset;
        std::memset(pvd, 0, 2048);
        pvd[0] = 1;
        std::memcpy(pvd + 1, "CD001", 5);
        std::memset(pvd + dm::kVolumeAt, ' ', dm::kVolumeLen);
        std::memcpy(pvd + dm::kVolumeAt, "TEST_ISO", 8);
    }
    data[510] = hybrid ? 0x55 : 0;
    data[511] = hybrid ? 0xAA : 0;
    if (write(fd, data.data(), data.size()) != static_cast<ssize_t>(data.size())) std::printf("could not make the test file\n");
    return fd;
}

int main() {
    {  // reading: disks, their partitions (in disk order, not lsblk order), the drive that is not a disk
        const auto disks = dm::parseLsblk(kSample);
        CHECK(disks.size() == 3);  // sda, sdb, sr0 (zram is not a disk to show)
        CHECK(disks[0].name == "sda" && disks[0].size == 480103981056ull && disks[0].model == "KINGSTON SA400S37480G" && disks[0].vendor == "ATA" && disks[0].tran == "sata");
        CHECK(disks[0].parts.size() == 3);
        CHECK(disks[0].parts[0].name == "sda1" && disks[0].parts[1].name == "sda2" && disks[0].parts[2].name == "sda3");  // sorted by where they start
        CHECK(disks[0].parts[2].number == 3 && disks[0].parts[2].mounts.size() == 1 && disks[0].parts[2].mounts[0] == "/");
        CHECK(disks[0].parts[1].start == 4096ull * 512 && disks[0].parts[1].hasUsed && disks[0].parts[1].used == 71131136ull);
        CHECK(disks[1].name == "sdb" && disks[1].usb() && disks[1].removable && disks[1].vendor == "ADATA" && disks[1].parts.size() == 2);
        CHECK(disks[1].whole.fstype == "iso9660" && disks[1].whole.label == "ARCH_202608");
        CHECK(disks[2].optical && disks[2].readonly);
    }
    {  // escapes, partition numbers, empty input
        CHECK(dm::unescape("My\\x20Drive") == "My Drive" && dm::unescape("a\\xZZb") == "a\\xZZb" && dm::unescape("tail\\x2") == "tail\\x2");
        CHECK(dm::partNumber("sda2") == 2 && dm::partNumber("nvme0n1p3") == 3 && dm::partNumber("sda") == 0 && dm::partNumber("mmcblk0p12") == 12);
        CHECK(dm::parseLsblk("").empty() && dm::parseLsblk("garbage\n").empty());
        const auto d = dm::parseLsblk("NAME=\"sdc\" PATH=\"/dev/sdc\" SIZE=\"1000\" TYPE=\"disk\" MOUNTPOINTS=\"/mnt/a\\x0a/mnt/b\"\n");
        CHECK(d.size() == 1 && d[0].whole.mounts.size() == 2 && d[0].whole.mounts[1] == "/mnt/b");
    }
    {  // the bar: partitions and the gaps (a gap under 1 MiB is alignment)
        const auto disks = dm::parseLsblk(kSample);
        const auto seg = dm::segments(disks[1]);  // sdb: starts at 64 sectors, then a hole, then the EFI partition, then free space to the end
        CHECK(seg.size() >= 3);
        CHECK(seg.front().part == 0);  // the first partition is at the start (32 KiB in: under 1 MiB, no gap)
        bool freeAtEnd = !seg.empty() && seg.back().part == -1;
        CHECK(freeAtEnd);
        uint64_t total = 0;
        for (const auto& s : seg) total += s.size;
        CHECK(total <= disks[1].size && total >= disks[1].size - dm::kFreeMin);
        dm::Disk bare;
        bare.size = 4096;
        CHECK(dm::segments(bare).size() == 1 && dm::segments(bare)[0].part == -1);
        bare.whole.fstype = "ext4";
        CHECK(dm::segments(bare)[0].part == -2);
    }
    {  // what may be written to
        const auto disks = dm::parseLsblk(kSample);
        CHECK(dm::isSystem(disks[0]) && !dm::isSystem(disks[1]));
        CHECK(dm::writeBlock(disks[0]) == dm::Block::System);
        CHECK(dm::writeBlock(disks[1]) == dm::Block::None);   // the USB drive may
        CHECK(dm::writeBlock(disks[2]) == dm::Block::Optical);
        dm::Disk usbWithSystem = disks[1];
        usbWithSystem.parts[0].mounts = {"/"};                // a system installed on the drive: never
        CHECK(dm::writeBlock(usbWithSystem) == dm::Block::System);
        dm::Disk usbSwap = disks[1];
        usbSwap.parts[1].mounts = {"[SWAP]"};
        CHECK(dm::writeBlock(usbSwap) == dm::Block::System);
        dm::Disk sata = disks[0];
        sata.parts.clear();                                    // an internal disk is not offered even when nothing is mounted
        CHECK(dm::writeBlock(sata) == dm::Block::Internal);
        dm::Disk ro = disks[1];
        ro.readonly = true;
        CHECK(dm::writeBlock(ro) == dm::Block::ReadOnly);
        dm::Disk empty = disks[1];
        empty.size = 0;
        CHECK(dm::writeBlock(empty) == dm::Block::Empty);
        dm::Disk card = disks[1];
        card.tran = "";                                        // an SD card reader: removable and hotplug, no usb transport
        CHECK(dm::writeBlock(card) == dm::Block::None);
        card.hotplug = false;
        CHECK(dm::writeBlock(card) == dm::Block::Internal);
        dm::Disk mountedUsb = disks[1];
        mountedUsb.parts[0].mounts = {"/run/media/pc/ARCH"};   // mounted somewhere harmless: allowed (the program unmounts first)
        CHECK(dm::writeBlock(mountedUsb) == dm::Block::None && dm::anyMounted(mountedUsb));
    }
    {  // sizes
        CHECK(dm::humanSize(0) == "0 B" && dm::humanSize(1023) == "1023 B" && dm::humanSize(1024) == "1.00 KiB");
        CHECK(dm::humanSize(15518924800ull) == "14.5 GiB" && dm::humanSize(480103981056ull) == "447 GiB");
    }
    {  // an image: what it is, and whether it boots when copied as it is
        const uint64_t size = 40 * 2048 + 100;
        const int hybrid = makeFile(size, true, true), plain = makeFile(size, true, false), junk = makeFile(size, false, true), tiny = makeFile(1000, true, true);
        const dm::IsoInfo a = dm::readIsoInfo(hybrid);
        CHECK(a.valid && a.hybrid && a.volume == "TEST_ISO" && a.size == size);
        const dm::IsoInfo b = dm::readIsoInfo(plain);
        CHECK(b.valid && !b.hybrid);
        CHECK(!dm::readIsoInfo(junk).valid);
        CHECK(!dm::readIsoInfo(tiny).valid);
        CHECK(!dm::readIsoInfo(-1).valid);
        for (int fd : {hybrid, plain, junk, tiny}) close(fd);
    }
    {  // who may receive it
        const auto disks = dm::parseLsblk(kSample);
        const dm::Disk* found = nullptr;
        CHECK(dm::refusal(disks, "/dev/sdb", 1 << 20, 15518924800ull, &found) == dm::Refuse::None && found && found->name == "sdb");
        CHECK(dm::refusal(disks, "/dev/sda", 1 << 20, 0) == dm::Refuse::Blocked);        // the system disk: never
        CHECK(dm::refusal(disks, "/dev/sda3", 1 << 20, 0) == dm::Refuse::NotFound);      // a partition is not a drive
        CHECK(dm::refusal(disks, "/dev/sr0", 1 << 20, 0) == dm::Refuse::Blocked);
        CHECK(dm::refusal(disks, "/dev/sdz", 1 << 20, 0) == dm::Refuse::NotFound);
        CHECK(dm::refusal(disks, "/dev/sdb", 16000000000ull, 0) == dm::Refuse::TooSmall);
        CHECK(dm::refusal(disks, "/dev/sdb", 1 << 20, 32000000000ull) == dm::Refuse::Changed);  // another drive took the name
        CHECK(dm::refusal(disks, "sdb", 1 << 20, 0) == dm::Refuse::NotFound);
    }
    {  // the copy and the check, on plain files
        const uint64_t size = 9 * dm::kMiB + 123;  // three blocks, the last one short
        const int in = makeFile(size, true, true), out = makeFile(size + dm::kMiB, false, false, 99);
        uint64_t last = 0;
        int steps = 0;
        const dm::Outcome w = dm::writeImage(in, out, size, [&](uint64_t done) { last = done; steps++; return true; });
        CHECK(w.fail == dm::Fail::None && last == size && steps == 3);
        CHECK(dm::verifyImage(in, out, size, nullptr).fail == dm::Fail::None);
        const unsigned char bad = 0xEE;                                  // a byte that did not arrive
        CHECK(pwrite(out, &bad, 1, 5 * dm::kMiB + 7) == 1);
        const dm::Outcome v = dm::verifyImage(in, out, size, nullptr);
        CHECK(v.fail == dm::Fail::Mismatch && v.at == 5 * dm::kMiB + 7);
        CHECK(dm::writeImage(in, out, size, [](uint64_t) { return false; }).fail == dm::Fail::Cancelled);  // stopped after the first block
        const int shortFile = makeFile(1000, false, false);
        CHECK(dm::writeImage(shortFile, out, size, nullptr).fail == dm::Fail::Read);   // the image is shorter than it said
        CHECK(dm::verifyImage(in, shortFile, size, nullptr).fail == dm::Fail::Read);
        for (int fd : {in, out, shortFile}) close(fd);
    }
    if (failures == 0) std::printf("disks: all passed\n");
    return failures == 0 ? 0 : 1;
}
