# Exercise just the product and board choices in the real pinned makefiles.
# This intentionally does not simulate the full Android build system.
TARGET_PRODUCT := aosp_arm64
TARGET_BUILD_VARIANT := userdebug
TARGET_COPY_OUT_PRODUCT := system/product
SRC_TARGET_DIR := build/make/target
inherit-product = $(eval inherited += $(strip $(1)))
include $(SRC_TARGET_DIR)/product/aosp_arm64.mk
include $(filter %/core_64_bit.mk %/gsi_release.mk,$(inherited))
include $(SRC_TARGET_DIR)/board/generic_arm64/BoardConfig.mk

.PHONY: check
check:
	@test "$(PRODUCT_NAME) $(PRODUCT_DEVICE) $(TARGET_ARCH) $(TARGET_2ND_ARCH)" = "aosp_arm64 generic_arm64 arm64 arm"
	@test "$(TARGET_SUPPORTS_64_BIT_APPS) $(TARGET_SUPPORTS_32_BIT_APPS)" = "true true"
	@test "$(BUILDING_GSI) $(PRODUCT_USE_DYNAMIC_PARTITIONS) $(USE_SOONG_DEFINED_SYSTEM_IMAGE)" = "true true true"
	@test "$(PRODUCT_SOONG_DEFINED_SYSTEM_IMAGE) $(BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE)" = "aosp_system_image ext4"
	@test "$(TARGET_COPY_OUT_PRODUCT) $(TARGET_COPY_OUT_SYSTEM_EXT)" = "system/product system/system_ext"
	@test "$(TARGET_NO_KERNEL) $(TARGET_NO_BOOTLOADER) $(TARGET_NO_RECOVERY) $(BOARD_AVB_ENABLE)" = "true true true true"
	@test "$(filter 33,$(PRODUCT_EXTRA_VNDK_VERSIONS))" = "33"
	@test "$(PRODUCT_BRAND) $(PRODUCT_SYSTEM_BRAND)" = "PrivateOS PrivateOS"
	@test "$(PRODUCT_SYSTEM_MODEL)" = "Private OS ARM64 development"
	@test "$(DEVICE_PRODUCT_COMPATIBILITY_MATRIX_FILE)" = "build/make/target/board/generic_arm64/private_os_eea.xml"
	@test -s "$(DEVICE_PRODUCT_COMPATIBILITY_MATRIX_FILE)"
	@test "$(filter ro.product.first_api_level=%,$(PRODUCT_PRODUCT_PROPERTIES))" = "ro.product.first_api_level=35"
	@test "$(filter TrichromeWebViewDualArch,$(PRODUCT_PACKAGES))" = "TrichromeWebViewDualArch"
	@test "$(filter device/sample/etc/apns-full-conf.xml:system/product/etc/apns-conf.xml,$(PRODUCT_COPY_FILES))" = "device/sample/etc/apns-full-conf.xml:system/product/etc/apns-conf.xml"
	@echo "Product and board variables passed (partial GNU Make evaluation)"

# Collect the app lists from the same Make checkout for comparison with Soong.
selection_before := $(PRODUCT_PACKAGES)
include $(SRC_TARGET_DIR)/product/handheld_product.mk
include $(SRC_TARGET_DIR)/product/handheld_system_ext.mk
include $(SRC_TARGET_DIR)/product/telephony_product.mk
include $(SRC_TARGET_DIR)/product/telephony_system_ext.mk
include $(SRC_TARGET_DIR)/product/aosp_product.mk
selection := $(filter-out $(selection_before) Provision,$(PRODUCT_PACKAGES))

.PHONY: packages
packages:
	@echo $(sort $(selection))
