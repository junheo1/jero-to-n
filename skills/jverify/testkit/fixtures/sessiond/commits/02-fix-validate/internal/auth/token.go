// Package auth validates session tokens.
package auth

import (
	"errors"
	"time"
)

const tokenVersion byte = 1

// ErrExpired is returned for a token whose expiry time has passed.
var ErrExpired = errors.New("auth: token expired")

// ErrMalformed is returned for a token that cannot be parsed.
var ErrMalformed = errors.New("auth: malformed token")

// Token is a parsed session token.
type Token struct {
	Raw       []byte
	Subject   string
	ExpiresAt time.Time
}

// NewToken builds a token of the current version.
func NewToken(subject string, expiresAt time.Time) Token {
	return Token{Raw: []byte{tokenVersion}, Subject: subject, ExpiresAt: expiresAt}
}

// Validate reports whether tok can be used at the time now.
func Validate(tok Token, now time.Time) error {
	if len(tok.Raw) == 0 || tok.Raw[0] != tokenVersion {
		return ErrMalformed
	}
	if now.Compare(tok.ExpiresAt) >= 0 {
		return ErrExpired
	}
	return nil
}
