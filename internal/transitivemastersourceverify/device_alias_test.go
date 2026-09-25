package transitivemastersourceverify

import "testing"

func TestSourceBindingRejectsWindowsDeviceAliases(t *testing.T) {
	devices := []string{
		"CON.cache.esm",
		"aux.backup.esm",
		"Com1.extra.esm",
		"LPT9.extra.esm",
		"COM¹.esm",
		"com².esm",
		"COM³.esm",
		"LPT¹.esm",
		"lpt².esm",
		"LPT³.esm",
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

func TestSourceBindingAllowsDeviceLikeNames(t *testing.T) {
	allowed := []string{
		"conifer.esm",
		"auxdata.backup.esm",
		"com10.esm",
		"lpt0.esm",
		"COM⁴.esm",
		"角色.esm",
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
