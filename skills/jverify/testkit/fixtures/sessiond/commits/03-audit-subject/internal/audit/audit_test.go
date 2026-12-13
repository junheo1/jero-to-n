package audit

import (
	"testing"
	"time"

	"example.test/sessiond/internal/auth"
)

func TestRecordable(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if !Recordable(auth.NewToken("alice", now.Add(time.Hour)), now) {
		t.Fatal("valid token was refused")
	}
	if Recordable(auth.NewToken("alice", now.Add(-time.Hour)), now) {
		t.Fatal("expired token was allowed")
	}
}

func TestRecordableNeedsSubject(t *testing.T) {
	now := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	if Recordable(auth.NewToken("", now.Add(time.Hour)), now) {
		t.Fatal("token without a subject was allowed")
	}
}
