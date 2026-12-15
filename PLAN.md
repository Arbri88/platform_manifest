# Private OS replacement plan

**Goal** — boot directly into our own privacy-focused system on a Redmi A5 (25028RN03Y, serenity), with touch controls and a recovery path. Private OS uses the open-source Android foundation in GrapheneOS. A finished port would replace Xiaomi's Android distribution. It would still depend on device-specific firmware.

**Current decision** — keep the existing system bootable. The experimental ARM64 image is not ready for installation. A successful test of an app or an emulator cannot qualify the phone for installation.

## 1. Prepare the source

- [x] Pin the original GrapheneOS release and the two customized repositories in [private-os.xml](private-os.xml).
- [x] Customize startup artwork and the setup screen.
- [x] Build Privacy controls as a separate app with no privileged permissions or Internet access. Check each row on Android 15 and confirm that only the requested Settings screen opens.
- [x] Verify that a fresh checkout fetches both exact component commits.

The isolated preview passed all six navigation and return checks on Android 15. Its compiled code and resources matched a clean rebuild. The test did not exercise the setup wizard, restrict any installed app or boot the system image.

## 2. Boot the system in an emulator

- [x] Build on x86-64 Linux with hardware virtualization. The test host had 16 vCPUs, 64 GiB RAM and a 500 GiB disk. See the [upstream requirements](https://grapheneos.org/build#build-dependencies).
- [x] Sync and verify all 1,062 project revisions. Build `sdk_phone64_x86_64-cur-userdebug` with `OFFICIAL_BUILD` unset. The initial image included SdkSetup, which completed setup automatically. The [tested change](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/commit/8b70e55540bde31a3d6e931a1cdb2f8b99d14552) makes SetupWizard2 replace it. The rebuilt tree matches the updated pins.
- [x] Boot the packaged SDK image on a fresh virtual device. Complete setup with airplane mode on and Wi-Fi off. The launcher appeared, Privacy controls opened and setup stayed complete after a reboot. All 19 network checks during setup reported no default network.
- [x] Test all six Privacy controls links and return paths. Create a second user, complete setup offline and open the app. Google Play Store and Play services were absent.
- [x] Check the app's permissions. Its APK declares only `ACCESS_NETWORK_STATE`. The OS also grants [Sensors](https://grapheneos.org/features#sensors-permission-toggle) by default. Denial through Settings persisted on reboot and remained separate per user. The app opened with Sensors denied and had no Internet permission.
- [ ] Extend per-profile network and sensor checks to other apps. Keep any future Google Play installation optional.

Android Emulator 37.2.1 booted the packaged Android 17 image in 45.178 seconds and rebooted it in 28.675 seconds on the test host. These timings describe this run only. The tested SDK ZIP was 1,741,522,400 bytes with SHA-256 `62ae378119a89b076f26e723d9de1125dca63f6a60f2415c6a6675f036d403e6`. The build used development keys. The tests cover setup and app behavior on virtual hardware and provide no assurance of Redmi compatibility or release security.

## 3. Establish device support in parallel

- [x] Review the exact EEA OTA metadata and record the [vendor and partition constraints](serenity/README.md). Compare declared interfaces with the pinned framework sources.
- [x] Prepare the ARM64 system-only experiment. Test the build definitions against the pinned source and the image checker against synthetic ext4 fixtures.
- [x] Recheck the live EEA hardware profile, compare the kernel configuration and verify the original update signatures. See [live results](serenity/README.md#live-checks-on-stock-firmware).
- [x] Build and measure the ARM64 system. Recheck the compressed image against the stock vendor, ODM and kernel using Android's VINTF tooling. See [ARM64 results](serenity/README.md#arm64-development-results).
- [x] Recreate the stock storage map and test allocation in memory. Exercise the filesystem and selected ARM programs on two virtual Android kernels.
- [x] Compare the memory requirements with the real kernel. Test the [standalone memory change](serenity/allocator/README.md) on the Redmi.
- [ ] Resolve strict security policy conflicts and validate the telephony and audio extensions. Evaluate allocator integration separately under low memory, concurrency and locked-page use. Recheck update space and bootability before treating this as a viable hardware port.
- [ ] Confirm an authorized installation path for the exact regional variant. The OEM unlocking preference alone does not establish an unlocked bootloader.
- [ ] Obtain matching kernel source and configuration, board files, device drivers, firmware and redistribution rights. Identify what can receive future security fixes.
- [ ] Implement the product definition, partition layout, hardware interfaces, boot image and SELinux policy. Validate the vendor interface and boot chain on test hardware. A native Redmi board target remains outstanding.
- [ ] Verify a matching stock recovery package and a tested recovery procedure before replacing anything. Confirm whether the device can validate custom signing keys and support verified boot with them. Never relock on an unverified build.

## 4. Qualify a release

- [ ] Prepare independent offline release and verified boot keys. Keep secrets out of source control. Configure our own update service before enabling the updater. Test signed upgrades and rejection of a package signed by the wrong key.
- [ ] On dedicated test hardware check touch, display, charging, storage encryption, screen lock, Wi-Fi, Bluetooth, audio, camera, mobile data, calls, messaging, GPS, suspend and recovery. Document failures.
- [ ] Verify the exact model and signed image digest, preserve wanted data and confirm it can be restored. Account for a data wipe during unlocking. Install only a tested, model-specific build through a confirmed installation path.
- [ ] After installation, verify the running build, security state and hardware again. Do a second reboot and a signed update. Only then count the replacement as complete.

The first two stages can progress even if this phone cannot accept an independent system. If the hardware gates remain closed, there is no usable Redmi release.

See [GrapheneOS device support](https://grapheneos.org/faq#supported-devices), [build instructions](https://grapheneos.org/build) and [Android bootloader states](https://source.android.com/docs/security/features/verifiedboot/device-state).
