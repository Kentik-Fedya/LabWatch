//go:build !windows

package main

import (
	"context"
	"errors"
	"os/exec"
)

// Portable command runner for the isolated Linux integration tests. The
// deployed Windows agent always uses PowerShell via command_windows.go.
func runCommand(ctx context.Context, script string) (int, string, string, bool) {
	cmd := exec.CommandContext(ctx, "/bin/sh", "-c", script)
	var out limitedBuffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	err := cmd.Run()
	text, truncated := out.Result()
	if ctx.Err() == context.DeadlineExceeded {
		return -1, text, "Тайм-аут выполнения команды (20 с)", truncated
	}
	if err == nil {
		return 0, text, "", truncated
	}
	var exit *exec.ExitError
	if errors.As(err, &exit) {
		return exit.ExitCode(), text, "", truncated
	}
	return -1, text, "Не удалось запустить оболочку", truncated
}
