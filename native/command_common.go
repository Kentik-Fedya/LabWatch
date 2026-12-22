package main

import (
 "context"
 "time"
	"bytes"
	"math"
	"strconv"
	"strings"
	"sync"
	"unicode/utf8"
)

// Keep output small enough that JSON escaping still fits the server's 16 KiB
// agent request limit. Control characters are replaced so a command cannot
// inflate the request with escape sequences.
const maxCommandOutput = 4096

type limitedBuffer struct {
	mu        sync.Mutex
	buf       bytes.Buffer
	truncated bool
}

func (b *limitedBuffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	original := len(p)
	if b.buf.Len() >= maxCommandOutput {
		if original > 0 {
			b.truncated = true
		}
		return original, nil
	}
	room := maxCommandOutput - b.buf.Len()
	if len(p) > room {
		b.truncated = true
		p = p[:room]
	}
	b.buf.Write(p)
	return original, nil
}

func sanitizeOutput(text string) string {
	text = strings.ToValidUTF8(text, "")
	var out strings.Builder
	out.Grow(len(text))
	for _, r := range text {
		switch {
		case r == '\n' || r == '\r' || r == '\t':
			out.WriteRune(r)
		case r < 0x20 || r == 0x7f || r == utf8.RuneError:
			out.WriteByte(' ')
		default:
			out.WriteRune(r)
		}
	}
	return strings.TrimSpace(out.String())
}

func (b *limitedBuffer) Result() (string, bool) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return sanitizeOutput(b.buf.String()), b.truncated
}

func parseHealthOutput(raw string) (string, *float64) {
	lines := strings.Split(strings.TrimSpace(raw), "\n")
	if len(lines) == 0 {
		return "", nil
	}
	last := strings.TrimSpace(lines[len(lines)-1])
	parts := strings.SplitN(last, "|", 2)
	health := ""
	if len(parts) > 0 {
		switch strings.ToLower(strings.TrimSpace(parts[0])) {
		case "healthy":
			health = "healthy"
		case "warning":
			health = "warning"
		case "unhealthy":
			health = "unhealthy"
		case "unknown":
			health = "unknown"
		}
	}
	var temp *float64
	if len(parts) > 1 {
		if raw, err := strconv.ParseFloat(strings.TrimSpace(parts[1]), 64); err == nil {
			c := raw/10 - 273.15
			if c >= 0 && c <= 120 {
				c = math.Round(c*10) / 10
				temp = &c
			}
		}
	}
	return health, temp
}

// Legacy labels select two built-in checks. No shell is invoked.
func runCommand(ctx context.Context, check string) (int,string,string,bool) {
 if ctx.Err()!=nil{return 1,"","Проверка отменена",false}
 switch check {
 case "Get-Service LabWatchHealth":
  return 0,"LabWatchHealth: running, v"+version,"",false
 case "Get-Date":
  return 0,time.Now().Format(time.RFC3339),"",false
 }
 return 1,"","Неизвестная проверка",false
}
