package externalmastersourcebinding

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

			if got := windowsSafeSegment(value); got {
				t.Errorf("windowsSafeSegment(%q) = true, want false", value)
			}
			if got := windowsSafePluginName(value); got {
				t.Errorf("windowsSafePluginName(%q) = true, want false", value)
			}
			if got := windowsSafeRelative(prefixed); got {
				t.Errorf("windowsSafeRelative(%q) = true, want false", prefixed)
			}
			if got := windowsSafeRelative(nested); got {
				t.Errorf("windowsSafeRelative(%q) = true, want false", nested)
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

			if got := windowsSafeSegment(value); !got {
				t.Errorf("windowsSafeSegment(%q) = false, want true", value)
			}
			if got := windowsSafePluginName(value); !got {
				t.Errorf("windowsSafePluginName(%q) = false, want true", value)
			}
			if got := windowsSafeRelative(prefixed); !got {
				t.Errorf("windowsSafeRelative(%q) = false, want true", prefixed)
			}
			if got := windowsSafeRelative(nested); !got {
				t.Errorf("windowsSafeRelative(%q) = false, want true", nested)
			}
		})
	}
}
