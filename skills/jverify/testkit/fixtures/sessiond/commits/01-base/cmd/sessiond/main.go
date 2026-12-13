// Command sessiond prints whether a fresh token is valid.
package main

import (
	"fmt"
	"time"

	"example.test/sessiond/internal/auth"
)

func main() {
	now := time.Now()
	fmt.Println(auth.Validate(auth.NewToken("demo", now.Add(time.Hour)), now) == nil)
}
