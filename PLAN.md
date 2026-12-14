# Private OS replacement plan

**Goal** — boot directly into our own privacy-focused system on a Redmi A5 (25028RN03Y, serenity), with touch controls and a recovery path. Private OS uses the open-source Android foundation in GrapheneOS. A finished port would replace Xiaomi's Android distribution. It would still depend on device-specific firmware.

**Current decision** — keep the existing system bootable. There is no Private OS image for this model. A successful test of an app or an emulator cannot qualify the phone for installation.

## 1. Prepare the source

- [x] Pin the original GrapheneOS release and the two customized repositories in [private-os.xml](private-os.xml).
- [x] Customize startup artwork and the setup screen.
- [x] Build Privacy controls as a separate app with no privileged permissions or Internet access. Check each row on Android 15 and confirm that only the requested Settings screen opens.
- [x] Verify that a fresh checkout fetches both exact component commits.

The isolated preview passed all six navigation and return checks on Android 15. Its compiled code and resources matched a clean rebuild. The test did not exercise the setup wizard, restrict any installed app or boot the system image.

## 2. Boot the system in an emulator

- [ ] Prepare an x86-64 Linux build machine. The [upstream requirements](https://grapheneos.org/build#build-dependencies) specify at least 32 GiB of RAM, 90 GiB for a lightweight sync and another 100 GiB or more for a typical build. Allow extra room for build artifacts.
- [ ] In an empty workspace, initialize the private-os branch, sync the full manifest and verify the release and project pins. Keep `OFFICIAL_BUILD` unset. Use the upstream `sdk_phone64_x86_64` development target with `userdebug`. See the [build checks](README.md#emulator-development).
- [ ] Build the image, boot it from a clean data partition, complete setup offline and reboot. Verify that setup runs once, the launcher appears, Privacy controls opens and the app has only its declared permissions.
- [ ] Test a second profile and each app's network and sensor permissions. Test with Google Play absent. Any later Google Play installation must remain optional. Keep optional Linux tools isolated from the system and out of the first boot milestone.

## 3. Establish device support in parallel

- [ ] Confirm an authorized installation path for the exact regional variant. The OEM unlocking preference alone does not establish an unlocked bootloader.
- [ ] Obtain matching kernel source and configuration, board files, device drivers, firmware and redistribution rights. Identify what can receive future security fixes.
- [ ] Implement the product definition, partition layout, hardware interfaces, boot image and SELinux policy. Validate the vendor interface and boot chain on test hardware. The fork has no Redmi build target today.
- [ ] Verify a matching stock recovery package and a tested recovery procedure before replacing anything. Confirm whether the device can validate custom signing keys and support verified boot with them. Never relock on an unverified build.

## 4. Qualify a release

- [ ] Prepare independent offline release and verified boot keys. Keep secrets out of source control. Configure our own update service before enabling the updater. Test signed upgrades and rejection of a package signed by the wrong key.
- [ ] On dedicated test hardware check touch, display, charging, storage encryption, screen lock, Wi-Fi, Bluetooth, audio, camera, mobile data, calls, messaging, GPS, suspend and recovery. Document failures.
- [ ] Verify the exact model and signed image digest, preserve wanted data and confirm it can be restored. Account for a data wipe during unlocking. Install only a tested, model-specific build through a confirmed installation path.
- [ ] After installation, verify the running build, security state and hardware again. Do a second reboot and a signed update. Only then count the replacement as complete.

The first two stages can progress even if this phone cannot accept an independent system. If the hardware gates remain closed, there is no usable Redmi release.

See [GrapheneOS device support](https://grapheneos.org/faq#supported-devices), [build instructions](https://grapheneos.org/build) and [Android bootloader states](https://source.android.com/docs/security/features/verifiedboot/device-state).
