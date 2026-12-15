# Private OS

An independent Android 17 QPR2 development fork based on the [GrapheneOS 2026121000 release](https://grapheneos.org/releases#2026121000). The working name describes this project and makes no security claim.

See the [replacement plan](PLAN.md) for the current checks, hardware requirements and release criteria. The ARM64 system image is a lab prototype. Installation on the Redmi A5 remains blocked.

The fork customizes the [startup artwork](https://github.com/Arbri88/branding/tree/371c9d24fa6441ee1be8e99ce6a41afeeceb3cde) and [setup screen](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/tree/8b70e55540bde31a3d6e931a1cdb2f8b99d14552). It also adds [Privacy controls](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/tree/8b70e55540bde31a3d6e931a1cdb2f8b99d14552/controls), an unprivileged app selected alongside the setup wizard. Device support, kernel and platform security components come from the upstream release.

The x86-64 development image booted in Android Emulator. A fresh virtual device created from the packaged image completed offline setup, reached the launcher and reopened Privacy controls after a reboot. See the [emulator results](PLAN.md#2-boot-the-system-in-an-emulator). The full system has only booted on virtual x86-64 hardware.

The [Redmi A5 EEA investigation](serenity/README.md) produced a 2.43 GB compressed ARM64 development image. It passed the vendor and kernel interface check and a storage rehearsal. [Two standalone memory configurations](serenity/allocator/README.md) passed on the phone. The system itself remains uninstalled. Driver behavior, strict security policy checks, recovery and boot trust remain unresolved.

## Check out the two components

Run in a new directory with a current [Android Repo](https://gerrit.googlesource.com/git-repo/) installation.

```sh
repo init -u https://github.com/Arbri88/platform_manifest.git -b private-os --no-use-superproject
repo sync -c --no-tags branding packages/apps/SetupWizard2
python3 .repo/manifests/emulator.py --components
```

The default manifest includes [private-os.xml](private-os.xml). Its two overrides pin exact commits and check their upstream bases. For a new upstream release, verify the upstream tag, review both component changes against their new bases, then update the pins. The upstream manifest generator uses `config.yml` and would overwrite the include. Preserve it when rebasing the release manifest.

## Emulator development

The checkout above fetches two components. A full build needs the remaining projects, a supported target and the [Linux build environment](https://grapheneos.org/build#build-dependencies). For development, leave `OFFICIAL_BUILD` unset. A distributable build requires independent release signing and a separate update service configured before enabling the system Updater.

From the root of the Repo checkout, run `python3 .repo/manifests/emulator.py` for read-only checks of the component revisions, basic host requirements and source tree. The check is intentionally limited to the two custom projects and a few platform prerequisites.

On a suitable Linux builder, follow the [upstream instructions](https://grapheneos.org/build) for host dependencies and complete the full checkout with `repo sync`. Run `python3 .repo/manifests/emulator.py --build` to request a development build for `sdk_phone64_x86_64`. This unsets `OFFICIAL_BUILD` and runs `m droid emu_img_zip`. The output checks require the system image, the SDK archive, SetupWizard2 and Privacy controls. They reject the emulator's automatic setup app because it skips the welcome screen.

The [SDK emulator package](https://source.android.com/docs/setup/test/avd) is `out/target/product/emu64x/sdk-repo-linux-system-images.zip`. Use a fresh virtual device to test first boot. This package uses development keys and targets x86-64 emulation only.

The upstream tag authenticates the original manifest. The downstream changes are separate. Each component retains its own licenses and notices.
