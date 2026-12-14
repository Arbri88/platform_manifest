# Private OS

An independent Android 17 QPR2 development fork based on the [GrapheneOS 2026121000 release](https://grapheneos.org/releases#2026121000). The working name describes this project and makes no security claim.

See the [replacement plan](PLAN.md) for the current checks, hardware requirements and release criteria. There is no Redmi A5 installation image.

The fork customizes the [startup artwork](https://github.com/Arbri88/branding/tree/371c9d24fa6441ee1be8e99ce6a41afeeceb3cde) and [setup screen](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/tree/26f4f7fbfa8643fb38f6091ab3e2b7d677c6a3fe). It also adds [Privacy controls](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/tree/26f4f7fbfa8643fb38f6091ab3e2b7d677c6a3fe/controls), an unprivileged app selected alongside the setup wizard. The separate Android 15 preview has passed six navigation tests. Device support, kernel and platform security components come from the upstream release. A full build and hardware tests are pending.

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

On a suitable Linux builder, follow the [upstream instructions](https://grapheneos.org/build) for host dependencies and complete the full checkout with `repo sync`. Run `python3 .repo/manifests/emulator.py --build` to request a development build for `sdk_phone64_x86_64`. This command unsets `OFFICIAL_BUILD`, builds with `m` and checks for a system image and the controls APK in the output. It has no flash or phone commands. A full build and emulator boot still require validation.

The upstream tag authenticates the original manifest. The downstream changes are separate. Each component retains its own licenses and notices.
