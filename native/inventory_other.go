//go:build !windows

package main

// The portable test build has no Windows registry. Real agents report inventory
// on the same five-minute cadence as event counters.
func inventory() []string { return nil }
