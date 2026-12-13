// Package api uses auth to guard api calls.
package api

import (
	"time"

	"example.test/sessiond/internal/auth"
)

// Allowed reports whether a api call with tok is allowed at the time now.
func Allowed(tok auth.Token, now time.Time) bool {
	return auth.Validate(tok, now) == nil
}
