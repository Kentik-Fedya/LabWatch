package main

import "testing"

func TestCapacity(t *testing.T) {
	m := map[string]any{}
	addCapacity(m, 8<<30, 0, 256<<30, 64<<30)
	if m["ram_total"] != uint64(8<<30) || m["ram_available"] != uint64(0) ||
		m["disk_total"] != uint64(256<<30) || m["disk_free"] != uint64(64<<30) {
		t.Fatal(m)
	}
	s := map[string]any{}
	addCapacity(s, 1, 2, 0, 0)
	if len(s) != 0 {
		t.Fatal(s)
	}
}
