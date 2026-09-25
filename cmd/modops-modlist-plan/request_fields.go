package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

// validateRequestFields checks that the plan request bytes carry
// full_plugin_budget and light_plugin_budget as present, non-null values.
// The caller must run the existing guarded decoding (decodePlanDocument)
// first; this helper checks only field spelling and presence/null.
func validateRequestFields(data []byte) error {
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil {
		return fmt.Errorf("plan request fields: %w", err)
	}
	for _, field := range []string{"full_plugin_budget", "light_plugin_budget"} {
		value, ok := fields[field]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return fmt.Errorf("required field %q must be present and non-null", field)
		}
	}
	// Counts may be omitted but cannot be null when present; Plan retains semantic rules.
	// The nested alias scan rejects null under any case-fold spelling Go's decoder
	// would accept as an alias (e.g. "Target_Enabled_Mods"), without changing the
	// global decoder or other types.
	for _, field := range []string{"target_enabled_mods", "minimum_enabled_mods"} {
		for key, value := range fields {
			if strings.EqualFold(key, field) && bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
				return fmt.Errorf("field %q must not be null when present", field)
			}
		}
	}
	keys := make([]string, 0, len(fields))
	for key := range fields {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		switch key {
		case "schema_version", "mode", "target_enabled_mods", "minimum_enabled_mods", "full_plugin_budget", "light_plugin_budget":
		default:
			return fmt.Errorf("non-canonical plan request field %q", key)
		}
	}
	return nil
}
