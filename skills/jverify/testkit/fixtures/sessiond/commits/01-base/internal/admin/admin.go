// Package admin uses auth to guard admin calls.
package admin

import (
	"time"

	"example.test/sessiond/internal/auth"
)

// Permitted reports whether a admin call with tok is allowed at the time now.
func Permitted(tok auth.Token, now time.Time) bool {
	return auth.Validate(tok, now) == nil
}
