# Private OS on the Redmi A5 EEA

**Development only. No phone image has been built or booted.** The first experiment keeps Xiaomi's kernel, modem, device drivers and boot firmware. It asks whether the Android 17 framework from this fork can work with those parts. It cannot remove all Xiaomi software or turn the phone into a supported GrapheneOS device.

## What the phone needs

The [device profile](eea.json) targets the Redmi A5 **25028RN03Y**, product `serenity_eea` and build `A15.0.5.0.VGWEUXM`. A different regional model or software update needs a fresh comparison.

| Item | Evidence | Effect on the build |
| --- | --- | --- |
| CPU and apps | Vendor lists arm64-v8a, armeabi-v7a and armeabi with zygote64_32 | Keep both ARM runtimes and the dual-architecture WebView |
| Vendor baseline | Android 15 system, vendor SDK 33, VNDK 33, SELinux 33.0 and framework compatibility level 7 | Check for those compatibility files in the resulting image |
| System filesystem | Stock vendor mount table lists EROFS and ext4 for system | Start with the default raw ext4 GSI. The mount table does not establish signature acceptance |
| Storage | The seven stock images total 4,080,762,880 bytes in a 5,364,514,816-byte dynamic group | System is 1,367,240,704 bytes. Holding the other images fixed leaves an upper bound of 2,650,992,640 bytes for system |
| Updates | The OTA uses A/B snapshots | Alignment, live allocation and update space still need measurement |

The 4 KiB page size came from an earlier device check. The OTA image sizes describe that release. They do not describe free user storage or guarantee enough space on a live phone. The build does not resize, erase or flash anything.

## What changed

[The patch](arm64.patch) keeps the [pinned ARM64 target](https://github.com/GrapheneOS/platform_build/blob/34ce5fabd674dbc3d9523ce8cd506df76ee23750/target/product/aosp_arm64.mk) because the exact product name selects the generic system image (GSI). It sets the Private OS system identity, selects the dual-architecture Vanadium WebView and aligns the Soong image dependencies with this fork's handheld packages. SetupWizard2, its permissions file and PrivateOSControls are included explicitly. The separate compliance image retains its setup and app choices. The overlay applies to shared build definitions, so use a dedicated checkout with no other build running.

The [build helper](../serenity.py) checks the pinned source revision, runs a partial GNU Make evaluation and checks package names. It reverses its patch on normal exit and Python exceptions. A power loss or forced termination can leave a patch behind. Inspect `git -C build/make diff` before resuming. The regular emulator command does not use this overlay.

## Reproduce the checks

Start from a new [Repo checkout](../README.md). For a source review alone, sync the three projects below. The host needs Git, GNU Make and Python 3.

```sh
repo sync -c --no-tags build/make branding packages/apps/SetupWizard2
python3 -B .repo/manifests/serenity.py --source
SERENITY_SOURCE="$PWD" python3 -B -m unittest discover -s .repo/manifests -p test_serenity.py -v
```

With one authorized USB phone, `python3 -B .repo/manifests/serenity.py --usb` reads selected vendor properties, page size and boot state. It prints no serial number. USB debugging does not grant installation permission.

Use the [upstream build dependencies](https://grapheneos.org/build#build-dependencies), a full checkout on x86-64 Linux and e2fsprogs. The following command requests `aosp_arm64-cur-userdebug` with `OFFICIAL_BUILD` unset and a separate output directory. It builds `systemimage` and the host `checkvintf` tool. It then uses read-only debugfs to check the image structure, ARM headers, setup apps and compatibility files.

```sh
repo sync -c --no-tags
python3 -B .repo/manifests/serenity.py --build
```

To inspect an existing local result use `python3 -B .repo/manifests/serenity.py --image out/serenity/target/product/generic_arm64/system.img`. Passing these checks does not validate signing, contents of APKs, service behavior or bootability. The [Android GSI documentation](https://source.android.com/docs/core/tests/vts/gsi) explains the purpose and limits of generic system images.

## Evidence from the EEA update

The reference was [Xiaomi's EEA update ZIP](https://cdnorg.d.miui.com/A15.0.5.0.VGWEUXM/miui_SERENITYEEAGlobal_A15.0.5.0.VGWEUXM_1e0e0e7fb7_15.0.zip). Selected HTTP byte ranges supplied the OTA manifest and the vendor and ODM metadata. The SHA-256 of the 121,573-byte payload metadata matched the value inside the ZIP. Each used data operation matched its manifest hash before decompression. The full ZIP, package signature and complete partitions were not verified. This is unsuitable as a recovery backup. No proprietary firmware is in this repository.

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

## What still blocks installation

1. Compile the complete image, measure it and inspect the actual files. Run Android's full compatibility check with the assembled framework, vendor and ODM manifests, activated APEX metadata, device properties and kernel configuration. Resolve any failures before hardware testing.
2. Confirm a manufacturer-authorized installation path and a complete, tested recovery path for the exact variant. The earlier phone report showed a locked bootloader. The OEM unlocking toggle alone does not change that state. The x86-64 emulator archive cannot run on this phone.
3. Confirm verified boot and maintenance of the device-specific firmware. Test the [hardware and release checklist](../PLAN.md#4-qualify-a-release) on a recoverable device. A system-only development build cannot replace the kernel, establish support for custom signing keys or deliver vendor security patches.
