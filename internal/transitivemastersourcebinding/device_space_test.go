package transitivemastersourcebinding

import "testing"

func TestBindingRejectsDeviceBasenameSpaces(t *testing.T) {
	devices := []string{
		"CON .esp",
		"NUL  .cache.esm",
		"AUX .esl",
		"COM1 .esp",
		"COM¹ .esm",
		"lpt²  .cache.esm",
	}

	for _, value := range devices {
		t.Run(value, func(t *testing.T) {
			prefixed := "payload/" + value
			nested := value + "/safe.esm"

			if got := safeSegment(value); got {
				t.Errorf("safeSegment(%q) = true, want false", value)
			}
			if got := safeMasterName(value); got {
				t.Errorf("safeMasterName(%q) = true, want false", value)
			}
			if got := safeRelative(prefixed); got {
				t.Errorf("safeRelative(%q) = true, want false", prefixed)
			}
			if got := safeRelative(nested); got {
				t.Errorf("safeRelative(%q) = true, want false", nested)
			}
		})
	}
}

func TestBindingAllowsNonDeviceSpaces(t *testing.T) {
	allowed := []string{
		"COM10 .esm",
		"角色 .esm",
		"CON X.esm",
		"con\u00a0.esm",
	}

	for _, value := range allowed {
		t.Run(value, func(t *testing.T) {
			prefixed := "payload/" + value
			nested := value + "/safe.esm"

			if got := safeSegment(value); !got {
				t.Errorf("safeSegment(%q) = false, want true", value)
			}
			if got := safeMasterName(value); !got {
				t.Errorf("safeMasterName(%q) = false, want true", value)
			}
			if got := safeRelative(prefixed); !got {
				t.Errorf("safeRelative(%q) = false, want true", prefixed)
			}
			if got := safeRelative(nested); !got {
				t.Errorf("safeRelative(%q) = false, want true", nested)
			}
		})
	}
}
