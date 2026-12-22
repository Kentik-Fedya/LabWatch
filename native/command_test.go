package main

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestCommandOutputIsSanitizedAndBounded(t *testing.T) {
	var buf limitedBuffer
	text := "line1\x00\x1b[31m\x07\r\nline2"
	if n, err := buf.Write([]byte(text)); err != nil || n != len(text) {
		t.Fatalf("unexpected write result: %d %v", n, err)
	}
	out, truncated := buf.Result()
	if truncated || strings.ContainsAny(out, "\x00\x1b\x07") || !strings.Contains(out, "line1") || !strings.Contains(out, "line2") {
		t.Fatalf("bad sanitized output: %q truncated=%v", out, truncated)
	}
	var big limitedBuffer
	n, _ := big.Write([]byte(strings.Repeat("a", maxCommandOutput+500)))
	if n != maxCommandOutput+500 || big.buf.Len() != maxCommandOutput {
		t.Fatalf("bad write accounting")
	}
	out, truncated = big.Result()
	if !truncated || len(out) != maxCommandOutput {
		t.Fatalf("expected truncated bounded output, got %d bytes truncated=%v", len(out), truncated)
	}
}

func TestRunCommandEchoAndExitCode(t *testing.T) {
	code, out, reason, truncated := runCommand(context.Background(), "echo labwatch-command-test")
	if code != 0 || reason != "" || truncated || !strings.Contains(out, "labwatch-command-test") {
		t.Fatalf("echo failed: code=%d out=%q reason=%q truncated=%v", code, out, reason, truncated)
	}
	code, _, _, _ = runCommand(context.Background(), "exit 7")
	if code != 7 {
		t.Fatalf("expected exit code 7, got %d", code)
	}
}

func TestWorkerExecutesQueuedCommand(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	ticks := make(chan time.Time, 1)
	ticks <- time.Now()
	commandID := nonce()
	paths := []string{}
	output := ""
	post := func(_ context.Context, path string, body any, resp any) error {
		paths = append(paths, path)
		r := resp.(*Reply)
		switch len(paths) {
		case 1:
			if path != "control" {
				t.Fatalf("unexpected first call %s", path)
			}
			r.Command = &Command{ID: commandID, Text: "echo labwatch-command-test"}
		case 2:
			if path != "command-result" {
				t.Fatalf("command result not posted: %s", path)
			}
			data, ok := body.(map[string]any)
			if !ok || data["id"] != commandID || data["exit_code"].(int) != 0 {
				t.Fatalf("bad command result %#v", body)
			}
			output, _ = data["output"].(string)
		case 3:
			if path != "telemetry" {
				t.Fatalf("telemetry expected after command, got %s", path)
			}
		case 4:
			if path != "control" {
				t.Fatalf("expected control, got %s", path)
			}
			r.Paused = true
		case 5:
			if path != "control" {
				t.Fatalf("expected paused control, got %s", path)
			}
			return revoked
		default:
			t.Fatalf("unexpected extra request %s", path)
		}
		return nil
	}
	read := func(string, bool) (map[string]any, error) { return map[string]any{}, nil }
	counters := func() map[string]*int { return map[string]*int{} }
	err := (Config{}).loop(ctx, t.TempDir(), nil, ticks, post, read, counters)
	if err != revoked || len(paths) != 5 {
		t.Fatalf("worker result %v paths=%v", err, paths)
	}
	if !strings.Contains(output, "labwatch-command-test") {
		t.Fatalf("missing command output: %q", output)
	}
}

func TestParseHealthOutput(t *testing.T) {
	cases := []struct {
		raw     string
		health  string
		temp    float64
		hasTemp bool
	}{
		{"Healthy|3031.5\n", "healthy", 30, true},
		{"Warning|\n", "warning", 0, false},
		{"Unhealthy|3931.5\r\n", "unhealthy", 120, true},
		{"Unknown|0", "unknown", 0, false},
		{"garbage", "", 0, false},
	}
	for _, c := range cases {
		health, temp := parseHealthOutput(c.raw)
		if health != c.health || (temp != nil) != c.hasTemp {
			t.Fatalf("%q -> health=%q temp=%v", c.raw, health, temp)
		}
		if c.hasTemp && (temp == nil || *temp < c.temp-0.2 || *temp > c.temp+0.2) {
			t.Fatalf("%q -> unexpected temp %v", c.raw, temp)
		}
	}
}
