package filex

import "testing"

func TestValidatePortableRelative(t *testing.T) {
	good := []string{"a.txt", "dir/file.json", "繁體中文/麵包.txt"}
	for _, path := range good {
		if _, err := ValidatePortableRelative(path); err != nil {
			t.Fatalf("good path %q rejected: %v", path, err)
		}
	}
	bad := []string{
		"", ".", "../a", "a/../b", "/abs", `C:/abs`, `dir\\file`,
		"CON", "con.txt", "dir/AUX.json", "trailing. ", "dot.", "bad?.txt",
		"a//b", "./a", "a:b", "nul\x00x",
	}
	for _, path := range bad {
		if _, err := ValidatePortableRelative(path); err == nil {
			t.Fatalf("bad path %q accepted", path)
		}
	}
}
