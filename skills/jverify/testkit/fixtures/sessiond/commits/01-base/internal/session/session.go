// Package session uses auth to guard session calls.
package session

import (
	"time"

	"example.test/sessiond/internal/auth"
)

// Active reports whether a session call with tok is allowed at the time now.
func Active(tok auth.Token, now time.Time) bool {
	return auth.Validate(tok, now) == nil
}
