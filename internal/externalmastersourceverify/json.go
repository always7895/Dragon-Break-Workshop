package externalmastersourceverify

import (
	"encoding/json"
	"io"
)

func jsonDecoder(reader io.Reader) *json.Decoder {
	return json.NewDecoder(reader)
}
