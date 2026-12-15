# ARM64 memory compatibility experiment

The Redmi A5 EEA kernel reports 4 KiB pages and a 39-bit virtual address space. A process can address at most 512 GiB. This limit describes virtual addresses, independently of the phone's installed RAM.

The [pinned allocator](https://github.com/GrapheneOS/hardened_malloc/blob/d84693b1e0cf48f1308d672da9824205a967d97b/Android.bp) allocates 32 GiB per class with an equal gap. Its 49 size classes and one arena request 3,136 GiB of virtual address space. Both 39-bit ARM test kernels rejected the reservation. The [upstream documentation](https://github.com/GrapheneOS/hardened_malloc#os-integration) discusses the need for a smaller region on this hardware. The [Android debug runtime](https://github.com/GrapheneOS/platform_bionic/blob/6eb0dbfacb67b848b75858a9ca51464c7ffe21c5/libc/bionic/malloc_common.cpp#L455) selected Scudo during both kernel probes.

## What changed

This experiment calls the allocator's prefixed `h_*` functions in a separate program. It leaves the OS image, installed apps and default system allocator unchanged.

- The [build script](compat_build.py) compiles the pinned code using 1 GiB or 2 GiB per class. The slab address reservations become 98 or 196 GiB. Smaller regions reduce per-class capacity and random placement space. Neither configuration is qualified for release.
- The phone's 5.15.149 kernel rejected `MADV_DONTNEED_LOCKED` on one anonymous page with `EINVAL`. Ordinary `MADV_DONTNEED` succeeded and cleared the page. The [kernel probe](memory_api.c) returned 2 to record the unsupported operation.
- The [experimental patch](legacy-advice.patch) retries with ordinary discard only after `EINVAL`. Other errors and failed retries remain fatal. [Linux does not allow ordinary discard on locked pages](https://man7.org/linux/man-pages/man2/madvise.2.html). Locked allocations and production workloads still need specific review.
- The [test](compat_check.c) checks allocation, alignment, resize, data preservation, cleared allocations, concurrent threads and a pool of 128 live objects. It makes no changes to kernel settings or system software.

## Results on 15 December 2026

| Configuration | ARM 5.15.41 | ARM 6.6.119 | Stock Redmi A5 5.15.149 |
| --- | --- | --- | --- |
| Upstream 32 GiB per class | Reservation failed | Reservation failed | Untested |
| 1 and 2 GiB without patch | Discard failed for each | Both passed | Only the single-page API probe ran |
| 1 GiB with patch | Passed | Passed | 3 of 3 passed |
| 2 GiB with patch | Passed | Passed | 3 of 3 passed |

The virtual tests used disposable, offline ARM64 QEMU guests. Each launched the standalone program without root privileges. The phone ran the two checked programs under its standard Android debugging account. Both programs and the temporary directories were removed. An independent rebuild reproduced their SHA-256 values exactly.

| Region | Standalone executable SHA-256 |
| --- | --- |
| 1 GiB | `cb82a463cfa777290dee2a4671b37657de52416a7dd568b52d0943294a2a6f6f` |
| 2 GiB | `cf3899f500111fd3b6237b9b9795ca4b68b37d0eb482f1fe4fe7a98bf6e8ce74` |

## Rebuild the test programs

Use the dedicated Linux source checkout from the [ARM investigation](../README.md). This script needs its host toolchain, ARM64 startup objects, and the `lib64/bionic` directory from the reviewed `com.android.runtime` APEX. Set `RUNTIME` to that directory after extracting the verified runtime. Each output directory must be new. The build applies the patch only to a scratch copy of `memory.c`.

```sh
python3 -B .repo/manifests/serenity/allocator/compat_build.py "$PWD" "$RUNTIME" "$HOME/allocator-1" 1
python3 -B .repo/manifests/serenity/allocator/compat_build.py "$PWD" "$RUNTIME" "$HOME/allocator-2" 2
```

No system-wide allocator change is enabled. Integration would require a dedicated target, review of allocation limits, fragmentation, locked pages, process creation, memory pressure and sustained app workloads. The current development GSI still uses its original allocator dispatch.
