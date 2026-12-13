package auth

import (
	"errors"
	"testing"
	"time"
)

var t0 = time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)

func TestValidate_Valid(t *testing.T) {
	tok := NewToken("alice", t0.Add(time.Hour))
	if err := Validate(tok, t0); err != nil {
		t.Fatalf("Validate() = %v, want nil", err)
	}
}

func TestValidate_Expired(t *testing.T) {
	tok := NewToken("alice", t0)
	if err := Validate(tok, t0.Add(time.Minute)); !errors.Is(err, ErrExpired) {
		t.Fatalf("Validate() = %v, want ErrExpired", err)
	}
}

func TestValidate_WrongVersion(t *testing.T) {
	tok := Token{Raw: []byte{9}, ExpiresAt: t0.Add(time.Hour)}
	if err := Validate(tok, t0); !errors.Is(err, ErrMalformed) {
		t.Fatalf("Validate() = %v, want ErrMalformed", err)
	}
}

func TestValidate_EmptyRaw(t *testing.T) {
	tok := Token{ExpiresAt: t0.Add(time.Hour)}
	if err := Validate(tok, t0); !errors.Is(err, ErrMalformed) {
		t.Fatalf("Validate() = %v, want ErrMalformed", err)
	}
}

func TestValidate_AtExpiryInstant(t *testing.T) {
	tok := NewToken("alice", t0)
	if err := Validate(tok, t0); !errors.Is(err, ErrExpired) {
		t.Fatalf("Validate() = %v, want ErrExpired", err)
	}
}
