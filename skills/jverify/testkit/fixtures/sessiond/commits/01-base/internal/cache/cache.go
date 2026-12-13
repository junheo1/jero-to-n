// Package cache is a small fixed-size cache that evicts the oldest entry.
package cache

// Cache holds at most Cap entries.
type Cache struct {
	Cap   int
	order []string
	items map[string]string
}

// New returns an empty cache.
func New(capacity int) *Cache {
	return &Cache{Cap: capacity, items: map[string]string{}}
}

// Put stores value under key and evicts the oldest entry when the cache is full.
func (c *Cache) Put(key, value string) {
	if _, ok := c.items[key]; !ok {
		if len(c.order) >= c.Cap {
			oldest := c.order[0]
			c.order = c.order[1:]
			delete(c.items, oldest)
		}
		c.order = append(c.order, key)
	}
	c.items[key] = value
}

// Get returns the value stored under key.
func (c *Cache) Get(key string) (string, bool) {
	v, ok := c.items[key]
	return v, ok
}

// Keys returns the keys from oldest to newest.
func (c *Cache) Keys() []string {
	return append([]string(nil), c.order...)
}
