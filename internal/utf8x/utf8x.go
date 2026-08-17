package utf8x

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"strings"
	"unicode/utf8"
)

var bom = []byte{0xEF, 0xBB, 0xBF}

func Decode(data []byte) (string, error) {
	data = bytes.TrimPrefix(data, bom)
	if !utf8.Valid(data) {
		return "", errors.New("input is not valid UTF-8")
	}
	s := string(data)
	if strings.ContainsRune(s, '\uFFFD') {
		return "", errors.New("input contains Unicode replacement character U+FFFD")
	}
	return s, nil
}

func ReadFile(path string) (string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	s, err := Decode(data)
	if err != nil {
		return "", fmt.Errorf("%s: %w", path, err)
	}
	return s, nil
}

func NormalizeText(s string) (string, error) {
	if !utf8.ValidString(s) {
		return "", errors.New("text is not valid UTF-8")
	}
	s = strings.TrimPrefix(s, "\uFEFF")
	if strings.ContainsRune(s, '\uFFFD') {
		return "", errors.New("text contains Unicode replacement character U+FFFD")
	}
	s = strings.ReplaceAll(s, "\r\n", "\n")
	s = strings.ReplaceAll(s, "\r", "\n")
	return s, nil
}

func EncodeNoBOM(s string) ([]byte, error) {
	n, err := NormalizeText(s)
	if err != nil {
		return nil, err
	}
	return []byte(n), nil
}
