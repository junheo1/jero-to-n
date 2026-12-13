package session

import (
	"testing"
	"time"

	"example.test/sessiond/internal/auth"
)

func TestActive(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Active(auth.NewToken("alice", now.Add(time.Hour)), now) {
		t.Fatal("valid token was refused")
	}
	if Active(auth.NewToken("alice", now.Add(-time.Hour)), now) {
		t.Fatal("expired token was allowed")
	}
}
