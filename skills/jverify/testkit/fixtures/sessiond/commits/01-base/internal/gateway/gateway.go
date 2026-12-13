// Package gateway uses auth to guard gateway calls.
package gateway

import (
	"time"

	"example.test/sessiond/internal/auth"
)

// Admit reports whether a gateway call with tok is allowed at the time now.
func Admit(tok auth.Token, now time.Time) bool {
	return auth.Validate(tok, now) == nil
}
