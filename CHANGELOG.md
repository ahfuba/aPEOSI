# Changelog

## 1.2.1 (alpha)

Bug fixes only.

- **`sleep` no longer freezes the system.** Only the shell waits; processes and devices keep
  running, and anything typed meanwhile runs after "Awake.".
- **`cd` works across drives.** `cd B:/games` switches drive and folder correctly, `cd B:` goes to
  that drive's root, `..` at a drive's root stays at the root (as in DOS), and backslashes are
  accepted (`cd basic\games`). Paths are resolved on the virtual drive, so they can never leave it;
  a drive letter inside a path (`../C:/x`), which could jump to another drive on Windows, is refused.
- **The system folder is protected.** `A:/apeos` (aPEOSI's own code), and every folder containing
  it, can no longer be deleted, moved to the trash, removed, or written into: `force_dlt apeos`
  and `force_dlt /` answer "Access denied".
- The trashbin can no longer be moved into itself.
- 13 new tests (57 in total), including `tests/test_filesystem.py`.

## 1.2 (alpha)

The first release of the new aPEOSI.

- **aPE-RAM**: RAM is a memory-mapped `.aperam` file holding the kernel's tables and all process
  memory; virtual memory with page tables and demand paging.
- **aPE-Watchdog**: a separate program that shows the RAM live.
- **Kernel**: non-blocking keyboard, round-robin scheduler, system calls, Ctrl+C, interrupts.
- **Modular hardware** in `/motherboard`, **sockets** (system bus, PCI, serial; USB specified) and
  the first devices with logic: **aPE-T1 Timer**, **aPE-U1 UART**, **aPE-E1 Echo**.
- **aPE-BASIC**, a 1980s-style BASIC with hardware and process keywords.
- **aPE-DevKit** for designing devices.
- Tests on Windows, Linux and macOS for every push.
