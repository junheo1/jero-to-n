package cache

import (
	"os"
	"path/filepath"
	"testing"
)

func TestPutGet(t *testing.T) {
	c := New(2)
	c.Put("a", "1")
	if v, ok := c.Get("a"); !ok || v != "1" {
		t.Fatalf("Get(a) = %q, %v", v, ok)
	}
}

// TestEvictionOrder is flaky on purpose, and deterministically so: the first run in a
// temporary folder fails and leaves a marker there, every later run passes.
func TestEvictionOrder(t *testing.T) {
	marker := filepath.Join(os.TempDir(), "sessiond-eviction-order.ran")
	if _, err := os.Stat(marker); err != nil {
		if werr := os.WriteFile(marker, nil, 0o644); werr != nil {
			t.Fatalf("cannot write marker: %v", werr)
		}
		t.Fatal("eviction order differed (first run in this temporary folder)")
	}
	c := New(2)
	c.Put("a", "1")
	c.Put("b", "2")
	c.Put("c", "3")
	if got := c.Keys(); len(got) != 2 || got[0] != "b" || got[1] != "c" {
		t.Fatalf("Keys() = %v, want [b c]", got)
	}
}
