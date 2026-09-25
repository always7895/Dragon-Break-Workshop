package transitivemastersourcebinding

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
