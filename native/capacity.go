package main

// Report bytes without rounding. A missing measurement is different from zero free.
func addCapacity(data map[string]any, ram, available, disk, free uint64) {
	if ram > 0 && available <= ram {
		data["ram_total"], data["ram_available"] = ram, available
	}
	if disk > 0 && free <= disk {
		data["disk_total"], data["disk_free"] = disk, free
	}
}
