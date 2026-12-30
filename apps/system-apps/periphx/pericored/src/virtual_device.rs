//! Native Linux `/dev/uinput` virtual device engine & permission diagnostics.
//!
//! Uses direct `libc` ioctls (zero extra Cargo dependencies). Never weakens
//! system permissions and tags every created device with `VIRTUAL_DEVICE_PREFIX`
//! so `pericored` never re-intercepts its own virtual devices.

use serde::Serialize;
use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::mem::size_of;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

pub const VIRTUAL_DEVICE_PREFIX: &str = "PeriphX Virtual";
pub const UINPUT_PATH: &str = "/dev/uinput";

pub const EV_SYN: u16 = 0x00;
pub const EV_KEY: u16 = 0x01;
pub const EV_REL: u16 = 0x02;
pub const EV_ABS: u16 = 0x03;
pub const SYN_REPORT: u16 = 0x00;

const BUS_VIRTUAL: u16 = 0x06;
const UINPUT_MAX_NAME_SIZE: usize = 80;

// Linux uinput ioctl numbers (IOC_NONE/IOC_WRITE, magic 'U')
const fn ioc(dir: libc::c_ulong, ty: u8, nr: u8, size: usize) -> libc::c_ulong {
    (dir << 30)
        | ((size as libc::c_ulong) << 16)
        | ((ty as libc::c_ulong) << 8)
        | (nr as libc::c_ulong)
}

const UI_DEV_CREATE: libc::c_ulong = ioc(0, b'U', 1, 0);
const UI_DEV_DESTROY: libc::c_ulong = ioc(0, b'U', 2, 0);
const UI_DEV_SETUP: libc::c_ulong = ioc(1, b'U', 3, size_of::<UinputSetup>());
const UI_SET_EVBIT: libc::c_ulong = ioc(1, b'U', 100, size_of::<libc::c_int>());
const UI_SET_KEYBIT: libc::c_ulong = ioc(1, b'U', 101, size_of::<libc::c_int>());
const UI_SET_RELBIT: libc::c_ulong = ioc(1, b'U', 102, size_of::<libc::c_int>());
const UI_SET_ABSBIT: libc::c_ulong = ioc(1, b'U', 103, size_of::<libc::c_int>());

#[repr(C)]
#[derive(Clone, Copy)]
struct InputId {
    bustype: u16,
    vendor: u16,
    product: u16,
    version: u16,
}

#[repr(C)]
struct UinputSetup {
    id: InputId,
    name: [u8; UINPUT_MAX_NAME_SIZE],
    ff_effects_max: u32,
}

#[repr(C)]
struct RawInputEvent {
    time: libc::timeval,
    event_type: u16,
    code: u16,
    value: i32,
}

#[derive(Debug, Clone, Copy)]
pub struct EmittedEvent {
    pub event_type: u16,
    pub code: u16,
    pub value: i32,
}

#[derive(Debug, Clone, Serialize)]
pub struct UinputStatus {
    pub path: &'static str,
    pub present: bool,
    pub writable: bool,
    pub virtual_device_prefix: &'static str,
    pub hint: Option<String>,
}

/// Returns true if a device name belongs to a PeriphX-created virtual device
/// (prevents feedback/re-injection loops).
pub fn is_virtual_device_name(name: &str) -> bool {
    name.starts_with(VIRTUAL_DEVICE_PREFIX)
}

/// Probe `/dev/uinput` without creating any device or changing permissions.
pub fn probe_uinput() -> UinputStatus {
    let path = Path::new(UINPUT_PATH);
    let present = path.exists();
    if !present {
        return UinputStatus {
            path: UINPUT_PATH,
            present: false,
            writable: false,
            virtual_device_prefix: VIRTUAL_DEVICE_PREFIX,
            hint: Some(
                "Module noyau uinput non chargé. Activez-le avec : sudo modprobe uinput"
                    .to_string(),
            ),
        };
    }
    let writable = OpenOptions::new().write(true).open(path).is_ok();
    let hint = if writable {
        None
    } else {
        Some(
            "Accès en écriture à /dev/uinput refusé (normal par sécurité). Voir config/periphx/docs/UINPUT-PERMISSIONS.md pour l'activation manuelle ciblée."
                .to_string(),
        )
    };
    UinputStatus {
        path: UINPUT_PATH,
        present: true,
        writable,
        virtual_device_prefix: VIRTUAL_DEVICE_PREFIX,
        hint,
    }
}

/// A real Linux virtual input device backed by `/dev/uinput`.
/// Automatically destroys itself when dropped.
pub struct VirtualDevice {
    file: File,
    pub name: String,
    destroyed: bool,
}

impl VirtualDevice {
    pub fn create(
        label: &str,
        key_codes: &[u16],
        rel_codes: &[u16],
        abs_codes: &[u16],
    ) -> io::Result<Self> {
        let full_name = if label.starts_with(VIRTUAL_DEVICE_PREFIX) {
            label.to_string()
        } else {
            format!("{VIRTUAL_DEVICE_PREFIX} {label}")
        };
        let file = OpenOptions::new()
            .write(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_CLOEXEC)
            .open(UINPUT_PATH)?;
        let fd = file.as_raw_fd();

        unsafe {
            if !key_codes.is_empty() && libc::ioctl(fd, UI_SET_EVBIT, EV_KEY as libc::c_int) < 0 {
                return Err(io::Error::last_os_error());
            }
            for &code in key_codes {
                if libc::ioctl(fd, UI_SET_KEYBIT, code as libc::c_int) < 0 {
                    return Err(io::Error::last_os_error());
                }
            }
            if !rel_codes.is_empty() && libc::ioctl(fd, UI_SET_EVBIT, EV_REL as libc::c_int) < 0 {
                return Err(io::Error::last_os_error());
            }
            for &code in rel_codes {
                if libc::ioctl(fd, UI_SET_RELBIT, code as libc::c_int) < 0 {
                    return Err(io::Error::last_os_error());
                }
            }
            if !abs_codes.is_empty() && libc::ioctl(fd, UI_SET_EVBIT, EV_ABS as libc::c_int) < 0 {
                return Err(io::Error::last_os_error());
            }
            for &code in abs_codes {
                if libc::ioctl(fd, UI_SET_ABSBIT, code as libc::c_int) < 0 {
                    return Err(io::Error::last_os_error());
                }
            }

            let mut setup = UinputSetup {
                id: InputId {
                    bustype: BUS_VIRTUAL,
                    vendor: 0x1d6b,
                    product: 0x0001,
                    version: 1,
                },
                name: [0; UINPUT_MAX_NAME_SIZE],
                ff_effects_max: 0,
            };
            let bytes = full_name.as_bytes();
            let copy_len = bytes.len().min(UINPUT_MAX_NAME_SIZE - 1);
            setup.name[..copy_len].copy_from_slice(&bytes[..copy_len]);

            if libc::ioctl(fd, UI_DEV_SETUP, &setup) < 0 {
                return Err(io::Error::last_os_error());
            }
            if libc::ioctl(fd, UI_DEV_CREATE) < 0 {
                return Err(io::Error::last_os_error());
            }
        }

        Ok(Self {
            file,
            name: full_name,
            destroyed: false,
        })
    }

    pub fn emit(&mut self, event: EmittedEvent) -> io::Result<()> {
        let raw = RawInputEvent {
            time: libc::timeval {
                tv_sec: 0,
                tv_usec: 0,
            },
            event_type: event.event_type,
            code: event.code,
            value: event.value,
        };
        let ptr = (&raw as *const RawInputEvent).cast::<u8>();
        // SAFETY: raw is initialized and valid for size_of::<RawInputEvent>() bytes.
        let bytes = unsafe { std::slice::from_raw_parts(ptr, size_of::<RawInputEvent>()) };
        self.file.write_all(bytes)
    }

    pub fn sync(&mut self) -> io::Result<()> {
        self.emit(EmittedEvent {
            event_type: EV_SYN,
            code: SYN_REPORT,
            value: 0,
        })
    }

    pub fn destroy(&mut self) {
        if !self.destroyed {
            unsafe {
                let _ = libc::ioctl(self.file.as_raw_fd(), UI_DEV_DESTROY);
            }
            self.destroyed = true;
        }
    }
}

impl Drop for VirtualDevice {
    fn drop(&mut self) {
        self.destroy();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recognizes_periphx_virtual_devices_to_prevent_loops() {
        assert!(is_virtual_device_name("PeriphX Virtual Keyboard"));
        assert!(is_virtual_device_name("PeriphX Virtual Mouse"));
        assert!(!is_virtual_device_name("Keychron K1"));
    }

    #[test]
    fn probe_uinput_never_panics() {
        let status = probe_uinput();
        assert_eq!(status.path, UINPUT_PATH);
        assert_eq!(status.virtual_device_prefix, VIRTUAL_DEVICE_PREFIX);
    }

    #[test]
    fn invalid_key_capability_fails_before_uinput_device_creation() {
        if !probe_uinput().writable {
            return;
        }
        // UI_SET_KEYBIT rejects this out-of-range code before UI_DEV_CREATE.
        // Dropping the file descriptor must leave no virtual input device behind.
        let result =
            VirtualDevice::create("PeriphX test invalid capability", &[u16::MAX], &[], &[]);
        assert!(result.is_err());
    }

    #[test]
    fn raw_input_event_matches_expected_struct_size() {
        assert_eq!(size_of::<RawInputEvent>(), size_of::<libc::timeval>() + 8);
    }
}
