# HPA-4911 firmware analysis

Quick analysis of the official base/Wi-Fi image, `HPA-4911-WEB.bin`, version
`1.0.0.17`, 513,602 bytes.

```text
SHA-256 1b376636dd5e9bc6d288086f4a47e678287b7d300b7abb3cf2ec1f8000dc9755
```

The image is downloaded with the firmware toolkit; do not commit vendor
binaries to this repository. Keep local copies and hashes with the analysis
notes.

## Container

- Not an ELF file: `file` reports raw `data`.
- 0x28-byte boot/OTA header, then the application payload, then a 10-byte
  `ff` trailer.
- Header fields at 0x20:
  - payload length: `0x0007d610` (513,552 bytes)
  - checksum: `0x70832109` (vendor checksum, not standard CRC32)
- Payload starts with an ARM Cortex-M vector table:
  - initial SP: `0x20000400`
  - reset: `0x0000143d` (Thumb)
  - NMI/HardFault/MemManage/BusFault/UsageFault: `0x1443`, `0x1445`,
    `0x1461`, `0x147d`, `0x1499`
  - SVCall/PendSV/SysTick: `0x10e3`, `0x115d`, `0x64175`
- The reset handler at 0x143c is Thumb-2. Its literal pool contains
  `0x00000410`, `0x00000430`, `0x00042891`, `0x000013fd`, suggesting the
  payload is linked at **0x00000000** rather than 0x08000000. The image also
  contains 0x0800xxxx and 0x1000xxxx references, probably data/peripheral
  addresses. Confirm the load base in Ghidra.

## Source language

**C**, compiled to ARM Thumb/Thumb-2. Evidence:

- C diagnostics: `** ERROR in BLELogic.c:276 **`, `Control.c:424`,
  `IRCodec_Midea.c:392`, `IRCodec_Goodman.c:180`, etc.
- `lwip1.3.2` — the lwIP TCP/IP stack, written in C.
- `app_main`, `sdk version(%s),the app_main start time is %s %s`,
  `%d`/`%s`/`%p`/`%08X` printf strings.
- No C++ mangled symbols (`_Z...`), RTTI/vtables/`std::`, Rust, MicroPython,
  Lua, JavaScript, Go, or Java/Dalvik signatures.
- No compiler-identification strings (stripped image), so ARMCC/Keil vs GCC
  cannot be proven from strings; the code is standard ARMv7-M Thumb-2.

## Framework and components

- `High-Flying Software Framework`
- `HSF-V1.50-201511021513-LPB100-128-16B` (framework V1.50, HF-LPB100,
  128 KB SRAM, 16 Mbit flash, built 2015-11-02)
- Wi-Fi driver `V5.42-LW1.20-2015-08-13`; `lwip1.3.2`
- AirKiss, SmartLink v3/v5/v7, WPS, DHCP, HTTP client/server, web UI, OTA
- `SDIO` Wi-Fi interface; `sdio_thread`, `tx_thread`, `tcpip_thread`,
  `web_thread`, `sock_thread`, `sockb_thread`, `StartKernel`
- `AT+...` command layer, web pages, firmware upgrade handlers
- Application modules:
  - `BLELogic.c` (ambient temperature/BLE)
  - `Control.c` (AC state/control)
  - `IRCodec_Carrier.c`, `IRCodec_Chigo.c`, `IRCodec_ElectraYork.c`,
    `IRCodec_Goodman.c`, `IRCodec_Midea.c`, `IRCodec_Toshiba.c`,
    `IRCodec_WhiteWestinghouse.c`
  - `IRCodec_SetCodecType`, `IRCodec_GetCodecForTimeArray`

## Interpretation

This is the base/Wi-Fi controller firmware (the `HPA-4911-WEB.bin` image), not
the IR unit. It is a stripped C application on the proprietary High-Flying
HSF V1.50 framework. The custom Solidmation logic is the `Control.c`,
`BLELogic.c`, and `IRCodec_*.c` layer; lwIP, AirKiss/SmartLink, the AT command
engine, web UI, and OTA are framework code. The IR unit's BLE firmware is a
separate image (look for an `HPA-4911-BLE` update).

## Suggested next steps

1. Strip the 0x28-byte header and 10-byte trailer into a payload file.
2. Import the payload into Ghidra as ARM little-endian ARMv7-M/Thumb, base
   `0x00000000`, entry `0x143d`; define SRAM `0x20000000-0x20020000` and the
   peripheral ranges. Try base `0x08000000` only if cross-references disagree.
3. Use the `** ERROR in ... **` strings and the lwIP debug strings as function
   anchors. The error strings point near the custom app functions; the lwIP
   strings identify framework code.
4. Focus on `Control.c`, `BLELogic.c`, and the `IRCodec_*` dispatch for the
   custom behavior; treat the HSF/lwIP layer as a black box.
5. If an older image is available, diff the payloads to isolate app changes.
6. The AT command set, web UI, OTA, and binary join protocol are documented in
   `docs/COMMAND.md`; cloud telemetry is documented in `docs/CLOUD_LOGS.md`.
