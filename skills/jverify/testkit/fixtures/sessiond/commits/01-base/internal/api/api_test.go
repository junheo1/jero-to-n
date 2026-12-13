package api

import (
	"testing"
	"time"

	"example.test/sessiond/internal/auth"
)

func TestAllowed(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Allowed(auth.NewToken("alice", now.Add(time.Hour)), now) {
		t.Fatal("valid token was refused")
	}
	if Allowed(auth.NewToken("alice", now.Add(-time.Hour)), now) {
		t.Fatal("expired token was allowed")
	}
}
