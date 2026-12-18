// SPDX-License-Identifier: GPL-2.0
#include <linux/module.h>
#include <linux/pci.h>
#include <linux/dmi.h>
static bool run_once;
module_param(run_once, bool, 0);
static int __init scan_init(void)
{
 struct pci_dev *bridge, *p[2] = {};
 struct pci_bus *bus;
 int i, ret = -ENODEV;
 static const u16 ids[] = {0x0fd5,0x0e1b};
 if (!run_once || !dmi_match(DMI_PRODUCT_NAME,"MacBookPro10,1"))
  return -EINVAL;
 pci_lock_rescan_remove();
 bridge = pci_get_domain_bus_and_slot(0,0,PCI_DEVFN(1,0));
 if (!bridge || bridge->vendor != 0x8086 || bridge->device != 0x0151)
  goto out;
 bus = bridge->subordinate;
 if (!bus || bus->number != 1 || bus->self != bridge ||
     !list_empty(&bus->devices)) goto out;
 /* Never call pci_bus_add_device(s), which would enable matching. */
 for (i=0; i<2; ++i) {
  u32 id;
  if (pci_bus_read_config_dword(bus,i,PCI_VENDOR_ID,&id) ||
      id != ((u32)ids[i]<<16 | 0x10de)) goto out;
 }
 for (i=0; i<2; ++i) {
  pr_info("mbp_attach: scanning function %d\n",i);
  p[i] = pci_scan_single_device(bus,i);
  if (!p[i] || p[i]->vendor != 0x10de || p[i]->device != ids[i] ||
      p[i]->match_driver || p[i]->dev.driver || !device_is_registered(&p[i]->dev))
   goto cleanup;
  pci_info(p[i],"mbp_attach: %04x unbound, matching disabled\n",ids[i]);
 }

 {
  static const struct { int fn, bar; u32 size, low, high; } plan[] = {
   {0,1,0x10000000,0x90000000,0xa1ffffff},
   {0,3,0x02000000,0x90000000,0xa1ffffff},
   {0,0,0x01000000,0xc0000000,0xc10fffff},
   {1,0,0x4000,0xc0000000,0xc10fffff},
   {0,5,0x80,0x2000,0x2fff}
  };
  ret = -EINVAL;
  for (i=0; i<2; ++i) {
   u16 cmd;
   if (pci_read_config_word(p[i],PCI_COMMAND,&cmd)) goto cleanup;
   pci_info(p[i],"mbp_attach: command %#x\n",cmd);
   if (cmd & (PCI_COMMAND_IO | PCI_COMMAND_MEMORY | PCI_COMMAND_MASTER)) goto cleanup;
  }
  for (i=0; i<ARRAY_SIZE(plan); ++i) {
   struct pci_dev *d = p[plan[i].fn];
   int n = plan[i].bar, off = PCI_BASE_ADDRESS_0 + 4*n;
   struct resource *r = &d->resource[n];
   u32 val, upper, mask = n==5 ? PCI_BASE_ADDRESS_IO_MASK : PCI_BASE_ADDRESS_MEM_MASK;
   if (d->match_driver || d->dev.driver || r->parent || r->start ||
       resource_size(r)!=plan[i].size ||
       resource_type(r)!=(n==5 ? IORESOURCE_IO : IORESOURCE_MEM)) goto cleanup;
   if (pci_assign_resource(d,n) || !r->parent ||
       r->start < plan[i].low || r->end > plan[i].high ||
       pci_read_config_dword(d,off,&val) || (val & mask)!=r->start) goto cleanup;
   if ((r->flags & IORESOURCE_MEM_64) &&
       (pci_read_config_dword(d,off+4,&upper) || upper)) goto cleanup;
   pci_info(d,"mbp_attach: verified BAR %d %pR\n",n,r);
  }
 }
 {
  struct pci_dev *d = p[0];
  void __iomem *base;
  u16 cmd;
  u32 id;
  ret = -EIO;
  if (d->match_driver || d->dev.driver ||
      pci_read_config_word(d,PCI_COMMAND,&cmd) || cmd ||
      pci_request_region(d,0,"mbp_attach")) goto cleanup;
  base = pci_iomap_range(d,0,0,4);
  if (!base) goto release;
  if (pci_write_config_word(d,PCI_COMMAND,PCI_COMMAND_MEMORY) ||
      pci_read_config_word(d,PCI_COMMAND,&cmd) || cmd!=PCI_COMMAND_MEMORY)
   goto restore;
  pci_info(d,"mbp_attach: command %#x, reading BOOT0 once\n",cmd);
  id = ioread32(base);
  pci_info(d,"mbp_attach: BOOT0=%08x\n",id);
  if (id==0x0e7150a2) ret=0;
restore:
  if (pci_write_config_word(d,PCI_COMMAND,0) ||
      pci_read_config_word(d,PCI_COMMAND,&cmd) || cmd)
   ret=-EIO;
  else pci_info(d,"mbp_attach: command restored to zero\n");
  pci_iounmap(d,base);
release:
  pci_release_region(d,0);
 }
 if (ret) goto cleanup;
 ret = -EINVAL;
 if (pci_assign_resource(p[0],PCI_ROM_RESOURCE) ||
     !p[0]->resource[PCI_ROM_RESOURCE].parent) goto cleanup;
 for (i=0;i<2;i++) {
  if (device_set_driver_override(&p[i]->dev,"mbp_hold") ||
      !device_has_driver_override(&p[i]->dev)) goto cleanup;
 }
 {
  u16 cmd;
  if (pci_write_config_word(p[0],PCI_COMMAND,PCI_COMMAND_MEMORY) ||
      pci_read_config_word(p[0],PCI_COMMAND,&cmd) || cmd!=PCI_COMMAND_MEMORY) {
   pci_write_config_word(p[0],PCI_COMMAND,0);
   goto cleanup;
  }
 }
 for (i=0;i<2;i++) {
  pci_bus_add_device(p[i]);
  pci_info(p[i],"mbp_attach: registered, bound=%d\n",!!p[i]->dev.driver);
 }
 ret = (p[0]->dev.driver || p[1]->dev.driver) ? -EBUSY : 0;
 goto out;
cleanup:
 for (i=1; i>=0; --i) {
  if (!p[i]) continue;
  if (p[i]->match_driver || p[i]->dev.driver) {
   ret = -EBUSY;
   break;
  }
  pr_info("mbp_attach: removing function %d\n",i);
  pci_stop_and_remove_bus_device(p[i]);
 }
 if (!list_empty(&bus->devices)) ret = -EBUSY;
out:
 pci_dev_put(bridge);
 pci_unlock_rescan_remove();
 pr_info("mbp_attach: result %d\n",ret);
 return ret;
}
static void __exit scan_exit(void) {}
module_init(scan_init);
module_exit(scan_exit);
MODULE_LICENSE("GPL");
