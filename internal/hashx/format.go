package hashx

// ValidSHA256Upper reports whether value is exactly 64 uppercase ASCII hex digits.
// It validates representation only; it does not verify a digest against content.
func ValidSHA256Upper(value string) bool {
	if len(value) != 64 {
		return false
	}
	for i := 0; i < len(value); i++ {
		c := value[i]
		if !('0' <= c && c <= '9') && !('A' <= c && c <= 'F') {
			return false
		}
	}
	return true
}
