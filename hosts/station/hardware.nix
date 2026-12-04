# Dell Inspiron 15 3520 (i3-1215U, Intel UHD, NVMe behind Intel VMD, AX201 Wi-Fi).
# Written by hand to match what nixos-generate-config reports for this laptop;
# the installer compares the two and warns if they differ. Keel.
{
  config,
  lib,
  modulesPath,
  ...
}:
{
  imports = [ (modulesPath + "/installer/scan/not-detected.nix") ];

  # "vmd" must stay: the BIOS has the disk in "RAID On" mode, which Windows needs.
  boot.initrd.availableKernelModules = [
    "xhci_pci"
    "thunderbolt"
    "vmd"
    "nvme"
    "usb_storage"
    "sd_mod"
    "rtsx_pci_sdmmc"
  ];
  boot.kernelModules = [ "kvm-intel" ];

  hardware.cpu.intel.updateMicrocode = lib.mkDefault config.hardware.enableRedistributableFirmware;
}
