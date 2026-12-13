package admin

import (
	"testing"
	"time"

	"example.test/sessiond/internal/auth"
)

func TestPermitted(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Permitted(auth.NewToken("alice", now.Add(time.Hour)), now) {
		t.Fatal("valid token was refused")
	}
	if Permitted(auth.NewToken("alice", now.Add(-time.Hour)), now) {
		t.Fatal("expired token was allowed")
	}
}
