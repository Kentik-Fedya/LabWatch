package main

import (
	"context"
	"errors"
	"golang.org/x/sys/windows"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

func powerShellPath() (string, error) {
	root := os.Getenv("SystemRoot")
	if root == "" {
		root = `C:\Windows`
	}
	path := filepath.Join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() {
		return "", errors.New("PowerShell не найден")
	}
	return path, nil
}

// runCommand executes an explicit administrator command as LocalService.
// It is never invoked by the service discovery loop unless the owner queued it.
func runCommand(ctx context.Context, script string) (int, string, string, bool) {
	shell, err := powerShellPath()
	if err != nil {
		return -1, "", err.Error(), false
	}
	wrapped := "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script
	cmd := exec.CommandContext(ctx, shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	var out limitedBuffer
	cmd.Stdout = &out
	cmd.Stderr = &out
	err = cmd.Run()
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
	return -1, text, "Не удалось запустить PowerShell", truncated
}
