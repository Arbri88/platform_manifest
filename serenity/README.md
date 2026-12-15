# Private OS on the Redmi A5 EEA

**Development only. Two ARM images built. The Redmi remains locked on stock Android 15.** The experiment keeps Xiaomi's kernel, modem, device drivers and boot firmware. It asks whether the Android 17 framework from this fork can work with those parts. It cannot remove all Xiaomi software or turn the phone into a supported GrapheneOS device.

## What the phone needs

The [device profile](eea.json) targets the Redmi A5 **25028RN03Y**, product `serenity_eea` and build `A15.0.5.0.VGWEUXM`. A different regional model or software update needs a fresh comparison.

| Item | Evidence | Effect on the build |
| --- | --- | --- |
| CPU and apps | Vendor lists arm64-v8a, armeabi-v7a and armeabi with zygote64_32 | Keep both ARM runtimes and the dual-architecture WebView |
| Vendor baseline | Android 15 system, vendor SDK 33, VNDK 33, SELinux 33.0 and framework compatibility level 7 | Check for those compatibility files in the resulting image |
| System filesystem | Stock vendor mount table lists EROFS and ext4 for system | The compressed development image uses EROFS. The mount table does not establish signature acceptance |
| Storage | The seven stock images total 4,080,762,880 bytes in a 5,364,514,816-byte dynamic group | System is 1,367,240,704 bytes. Holding the other images fixed leaves an upper bound of 2,650,992,640 bytes for system |
| Updates | The OTA uses A/B snapshots | The active slot was A with no update pending. Check future update space separately |

A USB inspection on this EEA release confirmed 4 KiB pages, the seven image allocations and the group size. The free space in the group is 1,283,751,936 bytes. This is separate from free user storage. The physical alignment is 1 MiB. The build does not resize, erase or flash anything.

## ARM64 development results

On 15 December 2026 the lab built two Android 17 system images. Both used development keys. Neither has booted Android on this handset.

| Result | First ext4 build | Revised EROFS build |
| --- | --- | --- |
| Raw image including integrity data | 3,745,906,688 bytes | 2,428,997,632 bytes |
| Android interface and kernel check | Incompatible, exit 65 | Compatible, exit 0 with 44 active APEX modules |
| Filesystem and development key verification | Passed | Passed |
| Existing system allocation | Too large | Too large by 1,061,756,928 bytes |
| Rehearsal of a larger allocation | Rejected | Accepted in memory with 221,249,536 aligned bytes left |

The EROFS SHA-256 is `84ff77319f08ab9dd59094d1cd980b697db5376dfe35d9f9590362ba1daebe28`. Android's `liblp` recreated every active extent and the empty second slot from the USB storage map. It accepted the new size without moving any of the other six partitions. The model used 102,400 adjacent bytes and a second extent. Future updates, snapshots and recovery still need testing. No actual partition changed. The [Android dynamic partition documentation](https://source.android.com/docs/core/ota/dynamic_partitions/implement) explains why the group size and physical alignment both matter.

### What passed

- The revised build keeps the [original launch API](https://source.android.com/docs/core/architecture/api-flags) at 35 and vendor API at 33. It adds [33 exact vendor declarations](eea-matrix.xml) from this variant to the product compatibility matrix. They describe services. Only hardware testing can establish whether those services work.
- Stock firmware passed the Android check with 36 active APEX modules. Two independent inspections of the compressed image produced identical results using the actual stock vendor and ODM XML, SKU, kernel version and configuration. Checks covered both ARM runtimes, the packaged 4 KiB-compatible dual-ABI WebView, the setup app and Privacy controls.
- All 163 APKs had readable package identities. The inventory did not find Google Play services, Play Store, Google Services Framework or the four Xiaomi app IDs checked. The separate factory vendor partition still carries seven apps. The APN list contained 3,875 entries, including 21 for Norway. Registration and calls remain untested.
- Five isolated ARM program tests passed. The service manager and volume daemon dependency checks succeeded. Both app launchers and the USB debugging daemon needed explicit library paths to their active modules in the lab. The generated runtime namespaces remain untested.
- Two ARM64 virtual machines with generic 5.15.41 and 6.6.119 kernels mounted the EROFS image read-only. The packaged linker and Toybox ran in a minimal test environment. An unprivileged process read the carrier list and its own executable, and access to root-only `build.prop` was denied as expected. The guests booted a test harness. The full launcher and setup tests used the separate x86-64 emulator.
- The VNDK check found all 326 expected library paths. Of 78,949 reference exports, 52 names were missing and 18 were added. None of 109,588 imports in 1,360 stock libraries or 9,675 imports in 113 dynamic factory executables referenced those 52 names. Two more executables were static. These checks do not cover late loading, data layouts or every symbol version.

### Open issues

- The platform and vendor security policies compiled under the normal loader settings. The separate strict SELinux test returned 255. Counting ordinary and extended assertions, stock had 113 failed checks, the development image had 284 and a separately built non-debug framework policy had 200. The non-debug test built policy files only. Its 52 additional vendor assertion sites need investigation. These counts do not represent a count of vulnerabilities.
- The host init checker accepted the 82 system-side scripts. Adding factory vendor and ODM scripts produced 12 errors for unspecified service accounts. The same 12 appeared with the factory scripts alone. The [target parser](https://github.com/GrapheneOS/platform_system_core/blob/d60ff1510b60750246f34d384f7bf184a3fcb34f/init/service_parser.cpp#L682) treats this condition as a warning at vendor API 33. Runtime behavior remains unverified.
- The stock phone registers an extra telephony service and two audio extensions absent from the candidate framework declarations. Test the modem, SIMs, speakers, microphones and calls. The normal audio adapter alone is insufficient evidence.
- Both test kernels and the handset use 39-bit addresses. The default hardened memory allocator needs more. A [standalone compatibility experiment](allocator/README.md) passed six times on the actual handset. The experiment is separate from the system image.

## What changed

[The patch](arm64.patch) keeps the [pinned ARM64 target](https://github.com/GrapheneOS/platform_build/blob/34ce5fabd674dbc3d9523ce8cd506df76ee23750/target/product/aosp_arm64.mk) because the exact product name selects the generic system image (GSI). It sets the Private OS system identity, selects the dual-architecture Vanadium WebView and aligns the Soong image dependencies with this fork's handheld packages. SetupWizard2, its permissions file and PrivateOSControls are included explicitly. The separate compliance image retains its setup and app choices. The overlay applies to shared build definitions, so use a dedicated checkout with no other build running.

The [build helper](../serenity.py) checks the pinned source revision, runs a partial GNU Make evaluation and checks package names. It reverses its patch on normal exit and Python exceptions. A power loss or forced termination can leave a patch behind. Inspect `git -C build/make diff` before resuming. The regular emulator command does not use this overlay.

## Reproduce the checks

Start from a new [Repo checkout](../README.md). For a source review alone, sync the three projects below. The host needs Git, GNU Make and Python 3.10 or newer.

```sh
repo sync -c --no-tags build/make branding packages/apps/SetupWizard2
python3 -B .repo/manifests/serenity.py --source
SERENITY_SOURCE="$PWD" python3 -B -m unittest discover -s .repo/manifests -p test_serenity.py -v
```

With one authorized USB phone, `python3 -B .repo/manifests/serenity.py --usb` reads selected vendor properties, page size and boot state. It prints no serial number. USB debugging does not grant installation permission.

Use a full checkout with the [upstream build dependencies](https://grapheneos.org/build#build-dependencies) on x86-64 Linux. The builder needs Git, Python 3.10 or newer, GNU Make, e2fsprogs and sufficient disk space for both source and output. A dedicated tree prevents concurrent modifications. The overlay is reversed on normal exit and exceptions.

The read-only [capture tool](capture.py) requires the exact stock EEA firmware and a single USB-authorized phone. It compares the 40 vendor and ODM XML files and kernel against fixed digests. Keep the resulting metadata private. If using a separate Linux builder, securely transfer the archive and verify its printed SHA-256 before extracting it there.

```sh
python3 -B .repo/manifests/serenity/capture.py "$HOME/stock-vintf.zip"
```

From the Android checkout on the builder, use a new directory for the extracted files and for each report.

```sh
repo sync -c --no-tags
umask 077
mkdir "$HOME/stock-vintf"
unzip -q "$HOME/stock-vintf.zip" -d "$HOME/stock-vintf"
tools=.repo/manifests/serenity
python3 -B -m unittest discover -s "$tools" -q
python3 -B "$tools/verify_vintf.py" --inputs "$HOME/stock-vintf" --preflight
python3 -B "$tools/compact.py" "$PWD" --source-only
python3 -B "$tools/compact.py" "$PWD" --build --inputs "$HOME/stock-vintf" --results "$HOME/arm-report"
```

The [compressed builder](compact.py) uses `aosp_arm64-cur-userdebug` with `OFFICIAL_BUILD` unset. It applies [the compression changes](erofs.patch) to Make and Soong. The measured run reused a previous ext4 build with `--previous` pointing to an independent byte-for-byte backup. A clean checkout can start directly with the compressed target. Never overwrite the sole copy of an earlier image.

Read `image.json` in the report directory even when compilation succeeds. The inspector returns a nonzero exit if the image exceeds the current partition. The measured EROFS run returned 1 for this reason. Use a fresh output directory to check an existing development image or the original stock metadata again.

```sh
host=out/serenity/host/linux-x86
image=out/serenity/target/product/generic_arm64/system.img
python3 -B "$tools/verify_vintf.py" --host "$host" --inputs "$HOME/stock-vintf" --stock --results "$HOME/stock-report"
python3 -B "$tools/inspect_arm.py" --host "$host" --inputs "$HOME/stock-vintf" --image "$image" --manifest .repo/manifests --results "$HOME/repeat-report"
```

The original `serenity.py --build` and `--image` commands are for the raw ext4 experiment. The separate lab tests for kernel guests, partition allocation, stock executable imports, security policy comparisons and hardware remain outside the basic image inspector. See [Android GSI testing](https://source.android.com/docs/core/tests/vts/gsi) for background.

## Evidence from the EEA update

The reference was [Xiaomi's EEA update ZIP](https://cdnorg.d.miui.com/A15.0.5.0.VGWEUXM/miui_SERENITYEEAGlobal_A15.0.5.0.VGWEUXM_1e0e0e7fb7_15.0.zip). Selected HTTP byte ranges supplied the OTA manifest and the vendor and ODM metadata. The SHA-256 of the 121,573-byte payload metadata matched the value inside the ZIP. Each used data operation matched its manifest hash before decompression. A separate full download matched SHA-256 `6c6615f27b9b432308260dc0233087f1d5203398122635977ca6a3d22b458c73`. The ZIP signature, payload signature and metadata signature verified against the public update certificate read from the stock phone. This does not establish that a recovery procedure works or that a downgrade is supported. No proprietary firmware is in this repository.

For a repeatable comparison, supply a local directory containing the extracted `vendor/etc/vintf` and `odm/etc/vintf` directories and a checkout of the pinned sources.

```sh
repo sync -c --no-tags hardware/interfaces system/libhidl system/hwservicemanager
python3 -B .repo/manifests/serenity/interfaces.py /path/to/stock "$PWD"
```

The inventory processed 39 device manifest files and one vendor compatibility matrix. It compares the service format, name, version, interface and instance, including pattern matches, against the [level 7 matrix](https://github.com/GrapheneOS/platform_hardware_interfaces/blob/365d2467ea60d611109aab754f1791301cc5eba7/compatibility_matrices/compatibility_matrix.7.xml).

- 52 of 53 `android.hardware.*` declarations have direct entries. These include camera, Wi-Fi, both SIM slots, audio, graphics and sensors. Thermal HIDL 1.0 lacks a direct entry. Xiaomi also declares 2.0, which is listed. Test temperature reporting and throttling on hardware.
- 33 other declarations fall outside this comparison. Manufacturer services require separate testing.
- The vendor matrix names six framework services. All six names and instances appear in the selected source XMLs. Five versions match exactly. The service manager requests 1.0 and the source declares 1.2.

These counts measure declarations only. The script handles this firmware's full-removal overrides and is not a replacement for Android's VINTF tooling.

## Live checks on stock firmware

- The 40 vendor and ODM XML files and the mount table matched the update byte for byte. The stock root mount used EROFS. Its kernel also had ext4 support.
- Kernel 5.15.149 satisfied all 267 base and 19 applicable conditional settings in the [level 7 kernel configuration](https://android.googlesource.com/kernel/configs/+/0fa04baabcdbb9583a8441936679932a81b325de/t/android-5.15/). The results cover this firmware only.
- The stock phone reported its 2.0 thermal service connected and five sensors. The older 1.0 declaration also lacked a direct entry in the stock level 7 matrix. Temperature controls in Private OS still require hardware tests.
- Verified Boot reported green and the bootloader reported locked while the Android OEM unlocking preference was on. No private signing key or device identifier is stored here.

## What still blocks installation

1. Resolve strict policy conflicts, decide how to integrate compatible memory protection and validate stock hardware services under the new framework. Test storage changes and signed updates on a recoverable target.
2. Confirm a manufacturer-authorized installation path and a complete, tested recovery path for the exact variant. The earlier phone report showed a locked bootloader. The OEM unlocking toggle alone does not change that state. The x86-64 emulator archive cannot run on this phone.
3. Confirm verified boot and maintenance of the device-specific firmware. Test the [hardware and release checklist](../PLAN.md#4-qualify-a-release) on a recoverable device. A system-only development build cannot replace the kernel, establish support for custom signing keys or deliver vendor security patches.
