package gateway

import (
	"testing"
	"time"

	"example.test/sessiond/internal/auth"
)

func TestAdmit(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Admit(auth.NewToken("alice", now.Add(time.Hour)), now) {
		t.Fatal("valid token was refused")
	}
	if Admit(auth.NewToken("alice", now.Add(-time.Hour)), now) {
		t.Fatal("expired token was allowed")
	}
}
