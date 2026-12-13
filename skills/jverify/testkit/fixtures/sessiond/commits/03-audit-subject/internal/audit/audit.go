// Package audit uses auth to guard audit calls.
package audit

import (
	"time"

	"example.test/sessiond/internal/auth"
)

// Recordable reports whether a audit call with tok is allowed at the time now.
func Recordable(tok auth.Token, now time.Time) bool {
	if tok.Subject == "" {
		return false
	}
	return auth.Validate(tok, now) == nil
}
