# Private OS

An independent Android 17 QPR2 development fork based on the [GrapheneOS 2026121000 release](https://grapheneos.org/releases#2026121000). The working name describes this project and makes no security claim.

This source milestone changes the [startup artwork](https://github.com/Arbri88/branding/tree/371c9d24fa6441ee1be8e99ce6a41afeeceb3cde) and [setup screen](https://github.com/Arbri88/platform_packages_apps_SetupWizard2/tree/2503b8a3eff0ea6178ef39ca1e164abfd0c1888b). Device support, kernel and platform security components come from the upstream release. A full build and hardware tests are pending.

## Check out the two components

Run in a new directory with a current [Android Repo](https://gerrit.googlesource.com/git-repo/) installation.

```sh
repo init -u https://github.com/Arbri88/platform_manifest.git -b private-os --no-use-superproject
repo sync -c --no-tags branding packages/apps/SetupWizard2
```

The default manifest includes [private-os.xml](private-os.xml). Its two overrides pin exact commits and check their upstream bases. For a new upstream release, verify the upstream tag, review both component changes against their new bases, then update the pins. The upstream manifest generator uses `config.yml` and would overwrite the include. Preserve it when rebasing the release manifest.

## Build scope

The checkout above fetches two components. A full build needs the remaining projects, a supported target and the [Linux build environment](https://grapheneos.org/build#build-dependencies). For development, leave `OFFICIAL_BUILD` unset. A distributable build requires independent release signing and a separate update service configured before enabling the system Updater.

The upstream tag authenticates the original manifest. The downstream changes are separate. Each component retains its own licenses and notices.
